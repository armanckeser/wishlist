"""Price tracking service.

Responsibilities:
- Decide which items may be tracked (guardrails)
- Fetch the current price of an item's product page, and refuse prices
  that came from a page which is no longer that product
- Record observations (PricePoint rows + denormalized summary on the item)
- Notify the owner on changes and when tracking gets paused

Network access is isolated in `fetch_price_observation` so the recording
and identity logic can be tested without touching the web.
"""

import logging
from datetime import datetime, timedelta, timezone
from typing import NamedTuple

from sqlmodel import Session, and_, col, or_, select

from app.core.exceptions import ValidationError
from app.features.notification.models import NotificationType
from app.features.notification.service import create_notification
from app.features.price_tracking.models import (
    CHECK_INTERVAL_HOURS,
    MANUAL_CHECK_COOLDOWN_MINUTES,
    MAX_CONSECUTIVE_FAILURES,
    PAUSED_RETRY_DAYS,
    PriceCheckFailureReason,
    PriceCheckOutcome,
    PriceCheckResultPublic,
    PriceHistoryPublic,
    PricePoint,
    PricePointPublic,
    PricePointSource,
    PriceTrackingPublic,
)
from app.features.price_tracking.verification import (
    is_listing_url,
    landed_elsewhere,
    verify_identity,
)
from app.features.url_parser.service import ParseError, parse_url
from app.features.wishlist_item.models import WishlistItem, WishlistItemStatus
from app.shared.currency import format_cents

logger = logging.getLogger(__name__)


# Prices outside this band relative to the last known price are treated as
# extraction mistakes (wrong variant, bundle price, "0.00" placeholder, ...).
MIN_PLAUSIBLE_RATIO = 0.2
MAX_PLAUSIBLE_RATIO = 5.0

# A reading this soon after the item was added is the baseline already - no
# need to draw the same price twice on the graph.
ADDED_POINT_MIN_GAP = timedelta(hours=1)

# Failures no amount of retrying will fix - the owner has to point the item
# at a working product link.
NEEDS_NEW_LINK = {
    PriceCheckFailureReason.GONE,
    PriceCheckFailureReason.LINK_MOVED,
    PriceCheckFailureReason.DIFFERENT_PRODUCT,
}


# =============================================================================
# Exceptions & helpers
# =============================================================================


class PriceCheckFailed(Exception):
    """A price could not be trusted. `message` is safe to show to users.

    `reason` is the machine-readable half: the UI turns it into a one-word
    status and the fix that goes with it.
    """

    def __init__(
        self,
        message: str,
        reason: PriceCheckFailureReason = PriceCheckFailureReason.UNREACHABLE,
        technical: str | None = None,
    ):
        self.message = message
        self.reason = reason
        self.technical = technical
        super().__init__(message)


class PriceObservation(NamedTuple):
    """A price we trust, and what proved it belongs to the item."""

    price_cents: int
    currency: str | None = None
    title: str | None = None
    final_url: str | None = None


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    """Normalize DB datetimes (SQLite returns naive) to aware UTC."""
    if dt is not None and dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def is_price_plausible(new_price_cents: int, reference_price_cents: int) -> bool:
    """Guardrail against wildly wrong extractions."""
    if new_price_cents <= 0:
        return False
    if reference_price_cents <= 0:
        return True
    ratio = new_price_cents / reference_price_cents
    return MIN_PLAUSIBLE_RATIO <= ratio <= MAX_PLAUSIBLE_RATIO


def is_eligible(item: WishlistItem) -> bool:
    """Can this item be tracked at all?

    Only pages we have already pulled a price from are eligible - this is the
    main guardrail against pointless daily fetches of pages we can't parse.
    """
    return bool(item.product_url) and item.price_verified_at is not None


def _reason_or_none(value: str | None) -> PriceCheckFailureReason | None:
    """Read the stored reason back, tolerating values we no longer know."""
    if not value:
        return None
    try:
        return PriceCheckFailureReason(value)
    except ValueError:
        return None


def tracking_to_public(item: WishlistItem) -> PriceTrackingPublic:
    """Build the embedded tracking summary for API responses."""
    return PriceTrackingPublic(
        enabled=item.price_tracking_enabled,
        eligible=is_eligible(item),
        paused=item.price_tracking_paused_at is not None,
        disabled_by_user=item.price_tracking_disabled_by_user,
        last_checked_at=item.price_checked_at,
        last_priced_at=item.price_verified_at,
        last_error=item.price_check_error,
        last_error_reason=_reason_or_none(item.price_check_reason),
        consecutive_failures=item.price_check_failures,
        original_price_cents=item.original_price_cents,
        lowest_price_cents=item.lowest_price_cents,
        previous_price_cents=item.previous_price_cents,
        price_changed_at=item.price_changed_at,
    )


# =============================================================================
# Fetching
# =============================================================================


# Short, plain messages. The UI pairs them with a one-word status, so they
# never need to explain what happened twice.
FAILURE_MESSAGES = {
    PriceCheckFailureReason.BLOCKED: "This store doesn't allow price checks.",
    PriceCheckFailureReason.UNREACHABLE: "Couldn't reach the store.",
    PriceCheckFailureReason.NO_PRICE: "No price on the page - it may be sold out.",
    PriceCheckFailureReason.GONE: "The store no longer has this page.",
    PriceCheckFailureReason.LINK_MOVED: "The link now opens a different page.",
    PriceCheckFailureReason.DIFFERENT_PRODUCT: "The page shows a different product.",
    PriceCheckFailureReason.IMPLAUSIBLE: "The price we found looks wrong.",
    PriceCheckFailureReason.NO_LINK: "No product link to check.",
}


def failure_message(reason: PriceCheckFailureReason) -> str:
    return FAILURE_MESSAGES[reason]


def _parse_error_reason(error: ParseError) -> PriceCheckFailureReason:
    detail = error.message
    if ":gone" in detail:
        return PriceCheckFailureReason.GONE
    if "challenge_page" in detail:
        return PriceCheckFailureReason.BLOCKED
    if "extraction_failed" in detail:
        return PriceCheckFailureReason.NO_PRICE
    return PriceCheckFailureReason.UNREACHABLE


async def fetch_price_observation(url: str, patient: bool = False) -> PriceObservation:
    """Fetch a product page and read its price.

    `patient` is for background checks: a slow page gets the time it needs.

    This is the only place that touches the network, so recording and
    identity logic can be tested without it.

    Raises:
        PriceCheckFailed: with a short message and a reason.
    """
    try:
        metadata, _method = await parse_url(url, patient=patient)
    except ParseError as e:
        reason = _parse_error_reason(e)
        raise PriceCheckFailed(
            failure_message(reason), reason, technical=e.message
        ) from e
    except Exception as e:  # network/library surprises must never crash the job
        logger.warning("Unexpected error checking price for %s: %s", url, e)
        raise PriceCheckFailed(
            failure_message(PriceCheckFailureReason.UNREACHABLE),
            PriceCheckFailureReason.UNREACHABLE,
            technical=str(e),
        ) from e

    if metadata.price_cents is None:
        # A discontinued product often redirects to the homepage or a listing.
        if landed_elsewhere(url, metadata.final_url) and is_listing_url(
            metadata.final_url
        ):
            raise PriceCheckFailed(
                failure_message(PriceCheckFailureReason.LINK_MOVED),
                PriceCheckFailureReason.LINK_MOVED,
                technical=f"redirected to {metadata.final_url}",
            )
        raise PriceCheckFailed(
            failure_message(PriceCheckFailureReason.NO_PRICE),
            PriceCheckFailureReason.NO_PRICE,
            technical="no price in metadata",
        )
    return PriceObservation(
        price_cents=metadata.price_cents,
        currency=metadata.currency,
        title=metadata.title,
        final_url=metadata.final_url,
    )


async def observe_item_price(
    item: WishlistItem, patient: bool = False
) -> PriceObservation:
    """Read the item's current price, refusing prices from the wrong page.

    A link that has rotted often still answers with HTTP 200 - the store
    redirects it to a category listing or a replacement product, and the
    first price on that page is not this item's price. Anything we can't
    recognise as the tracked product is a failure, never a new price.

    Raises:
        PriceCheckFailed: with a short message and a reason.
    """
    if not item.product_url:
        raise PriceCheckFailed(
            failure_message(PriceCheckFailureReason.NO_LINK),
            PriceCheckFailureReason.NO_LINK,
        )

    observation = await fetch_price_observation(item.product_url, patient)
    verdict = verify_identity(
        product_url=item.product_url,
        final_url=observation.final_url,
        page_title=observation.title,
        item_title=item.title,
        verified_title=item.price_verified_title,
    )
    if not verdict.ok and verdict.reason is not None:
        raise PriceCheckFailed(
            failure_message(verdict.reason), verdict.reason, technical=verdict.detail
        )
    return observation


# =============================================================================
# Recording (no network)
# =============================================================================


def _add_point(
    session: Session,
    item: WishlistItem,
    price_cents: int,
    source: PricePointSource,
    now: datetime,
) -> None:
    session.add(
        PricePoint(
            item_id=item.id,
            recorded_at=now,
            price_cents=price_cents,
            currency=item.currency,
            source=source,
            verified=True,
        )
    )


class HistorySummary(NamedTuple):
    """The summary columns, derived rather than accumulated."""

    lowest_price_cents: int
    previous_price_cents: int | None
    price_changed_at: datetime | None


def summarize_history(
    *,
    added_at: datetime | None,
    original_price_cents: int | None,
    points: list[tuple[datetime, int]],
    current_price_cents: int,
) -> HistorySummary:
    """Read the summary off the price series instead of accumulating it.

    A running minimum can never recover from one bad reading - the wrong
    number stays the item's "lowest" for good. Deriving the summary means
    dropping a bad reading is all it takes to put the item right.
    """
    series: list[tuple[datetime | None, int]] = []
    if original_price_cents is not None:
        series.append((added_at, original_price_cents))
    series.extend(sorted(points, key=lambda p: p[0]))
    if not series or series[-1][1] != current_price_cents:
        series.append((None, current_price_cents))

    lowest = min(price for _, price in series)

    previous: int | None = None
    changed_at: datetime | None = None
    for index in range(len(series) - 1, 0, -1):
        if series[index][1] != series[index - 1][1]:
            previous = series[index - 1][1]
            changed_at = series[index][0]
            break

    return HistorySummary(lowest, previous, changed_at)


def seed_tracking(
    session: Session,
    item: WishlistItem,
    observation: PriceObservation,
    now: datetime | None = None,
) -> None:
    """Enable tracking for a freshly verified price (no commit).

    Used when an item is created from a parsed URL and when a user turns
    tracking on after a successful live check.
    """
    now = now or _utcnow()
    price_cents = observation.price_cents
    if observation.title:
        item.price_verified_title = observation.title[:255]
    item.price_tracking_enabled = True
    item.price_tracking_paused_at = None
    item.price_verified_at = now
    item.price_checked_at = now
    item.price_check_failures = 0
    item.price_check_error = None
    item.price_check_reason = None
    if item.original_price_cents is None:
        item.original_price_cents = price_cents
    item.lowest_price_cents = (
        price_cents
        if item.lowest_price_cents is None
        else min(item.lowest_price_cents, price_cents)
    )
    _add_point(session, item, price_cents, PricePointSource.INITIAL, now)
    session.add(item)


def reset_tracking(session: Session, item: WishlistItem) -> None:
    """Forget what we read from the old page (no commit).

    Called when the product URL changes: those readings came from a
    different page, and the new one has to prove it can be parsed again.
    The price the item was *added* at survives - that belongs to the item,
    not to whichever link was on it, and it keeps the graph's starting
    point honest after the owner fixes a link.
    """
    item.price_tracking_enabled = False
    item.price_tracking_paused_at = None
    item.price_verified_at = None
    item.price_checked_at = None
    item.price_check_failures = 0
    item.price_check_error = None
    item.price_check_reason = None
    item.price_verified_title = None
    item.lowest_price_cents = None
    item.previous_price_cents = None
    item.price_changed_at = None
    for point in session.exec(
        select(PricePoint).where(PricePoint.item_id == item.id)
    ).all():
        session.delete(point)
    session.add(item)


def start_price_series(
    session: Session, item: WishlistItem, price_cents: int, currency: str | None
) -> None:
    """Take a price that can't be compared with the ones before it (no commit).

    Readings in another currency stay on record but leave the graph and the
    summary, so the difference between two currencies never shows as a drop.
    """
    item.currency = currency
    item.price_cents = price_cents
    points = get_price_points(session, item)
    item.original_price_cents = points[0].price_cents if points else price_cents
    refresh_summary(session, item)


def _settle_currency(
    session: Session, item: WishlistItem, observation: PriceObservation
) -> None:
    """Line the item up with the currency the shop states (no commit).

    An item without a currency was priced before currencies were read. Its
    number may be in any currency, and may be a misread "1.299,00".

    Raises:
        PriceCheckFailed: if a changed price could be in another currency.
    """
    price_cents, stated = observation.price_cents, observation.currency
    old_price = item.price_cents
    if price_cents <= 0 or stated == item.currency:
        return
    if stated is None:
        if item.currency == "USD" or price_cents == old_price:
            return
        raise PriceCheckFailed(
            "The page doesn't say which currency the price is in.",
            PriceCheckFailureReason.IMPLAUSIBLE,
            technical=f"price without a currency, expected {item.currency}",
        )

    if item.currency is None:
        points = get_price_points(session, item)
        labels = [p.currency for p in points if p.currency]
        # Without a label the price was shown as dollars.
        label = labels[-1] if labels else "USD"
        references = [old_price, item.original_price_cents or old_price]
        believable = all(is_price_plausible(price_cents, r) for r in references)
        if stated == "USD" == label or (
            believable and (label == stated or price_cents == old_price)
        ):
            for point in points:
                if point.currency in (None, label):
                    point.currency = stated
                    session.add(point)
            item.currency = stated
            return
        if label == stated:
            # Same currency, impossible change: the old readings were misread.
            # Without a label they stay on record and off the graph.
            for point in points:
                point.currency = None
                session.add(point)

    start_price_series(session, item, price_cents, stated)


def apply_price_observation(
    session: Session,
    item: WishlistItem,
    observation: PriceObservation,
    source: PricePointSource,
    now: datetime | None = None,
    notify: bool = True,
) -> PriceCheckOutcome:
    """Record a price we trust (no commit).

    Updates the item's current price when it changed, keeps the summary
    columns in sync, appends a PricePoint and optionally notifies the owner.

    Raises:
        PriceCheckFailed: if the price fails the plausibility guardrail.
    """
    now = now or _utcnow()
    _settle_currency(session, item, observation)
    old_price = item.price_cents
    price_cents = observation.price_cents

    if not is_price_plausible(price_cents, old_price):
        raise PriceCheckFailed(
            f"{format_cents(price_cents, item.currency)} is too far from "
            f"{format_cents(old_price, item.currency)} to trust.",
            PriceCheckFailureReason.IMPLAUSIBLE,
            technical=f"implausible price {price_cents} vs {old_price}",
        )

    item.price_verified_at = now
    item.price_checked_at = now
    item.price_check_failures = 0
    item.price_check_error = None
    item.price_check_reason = None
    if observation.title:
        # Baseline for the next check: what this page calls itself today.
        item.price_verified_title = observation.title[:255]
    # A successful check is proof the page is trackable - start tracking it
    # automatically, no button required, unless the owner turned it off.
    if not item.price_tracking_disabled_by_user:
        item.price_tracking_enabled = True
        item.price_tracking_paused_at = None
    if item.original_price_cents is None:
        item.original_price_cents = old_price
    _add_point(session, item, price_cents, source, now)

    outcome = PriceCheckOutcome.UNCHANGED
    if price_cents != old_price:
        outcome = (
            PriceCheckOutcome.DROPPED
            if price_cents < old_price
            else PriceCheckOutcome.INCREASED
        )
        item.price_cents = price_cents
        if notify:
            _notify_price_change(session, item, old_price, price_cents, outcome)

    # This reading is one we can vouch for, so anything recorded before we
    # could tell a product page from a category listing goes. Then the
    # summary is rebuilt from what survives.
    drop_unverified_points(session, item)
    refresh_summary(session, item)

    session.add(item)
    return outcome


def drop_unverified_points(session: Session, item: WishlistItem) -> int:
    """Forget readings taken before their page could be checked (no commit).

    Returns:
        How many readings were dropped.
    """
    stale = session.exec(
        select(PricePoint)
        .where(PricePoint.item_id == item.id)
        .where(col(PricePoint.verified).is_(False))
    ).all()
    for point in stale:
        session.delete(point)
    if stale:
        logger.info("Dropped %d unverified price points for %s", len(stale), item.id)
    return len(stale)


def refresh_summary(session: Session, item: WishlistItem) -> None:
    """Rebuild the summary columns from the readings on record (no commit)."""
    session.flush()
    summary = summarize_history(
        added_at=_aware(item.added_at),
        original_price_cents=item.original_price_cents,
        points=[
            (_aware(p.recorded_at) or _utcnow(), p.price_cents)
            for p in get_price_points(session, item)
        ],
        current_price_cents=item.price_cents,
    )
    item.lowest_price_cents = summary.lowest_price_cents
    item.previous_price_cents = summary.previous_price_cents
    item.price_changed_at = summary.price_changed_at
    session.add(item)


def record_check_failure(
    session: Session,
    item: WishlistItem,
    message: str,
    reason: PriceCheckFailureReason = PriceCheckFailureReason.UNREACHABLE,
    now: datetime | None = None,
    notify: bool = True,
) -> bool:
    """Record a failed check (no commit). The item's price is left alone.

    Returns:
        True if tracking was paused because of repeated failures.
    """
    now = now or _utcnow()
    item.price_checked_at = now
    item.price_check_failures += 1
    item.price_check_error = message[:500]
    item.price_check_reason = reason.value
    paused = False

    if item.price_check_failures >= MAX_CONSECUTIVE_FAILURES:
        was_eligible = is_eligible(item)
        already_paused = item.price_tracking_paused_at is not None
        item.price_tracking_enabled = False
        item.price_tracking_paused_at = item.price_tracking_paused_at or now
        paused = True
        if notify and not already_paused:
            if reason in NEEDS_NEW_LINK:
                title = "Check this link"
                body = f"{item.title}: the link no longer opens that product."
            elif was_eligible:
                title = "Price tracking paused"
                body = (
                    f"We couldn't check {item.title} for a few days. "
                    "We'll keep trying."
                )
            else:
                title = "Price tracking unavailable"
                body = f"We couldn't find a price for {item.title}."
            create_notification(
                session=session,
                user_id=item.owner_id,
                notification_type=NotificationType.PRICE_TRACKING_PAUSED,
                title=title,
                message=body,
                payload={
                    "item_id": str(item.id),
                    "reason": reason.value,
                    "detail": message,
                },
                send_push=True,
                image_url=item.image_url,
            )

    session.add(item)
    return paused


def _notify_price_change(
    session: Session,
    item: WishlistItem,
    old_price: int,
    new_price: int,
    outcome: PriceCheckOutcome,
) -> None:
    dropped = outcome == PriceCheckOutcome.DROPPED
    diff = abs(new_price - old_price)
    pct = round(diff / old_price * 100) if old_price else 0
    direction = "dropped" if dropped else "went up"
    create_notification(
        session=session,
        user_id=item.owner_id,
        notification_type=(
            NotificationType.PRICE_DROP if dropped else NotificationType.PRICE_INCREASE
        ),
        title="Price drop" if dropped else "Price went up",
        message=(
            f"{item.title} {direction} to {format_cents(new_price, item.currency)} "
            f"(was {format_cents(old_price, item.currency)}, "
            f"{'-' if dropped else '+'}{pct}%)"
        ),
        payload={
            "item_id": str(item.id),
            "old_price_cents": old_price,
            "new_price_cents": new_price,
        },
        send_push=True,
        image_url=item.image_url,
    )


# =============================================================================
# Queries
# =============================================================================


def get_price_points(session: Session, item: WishlistItem) -> list[PricePoint]:
    """The item's readings in its own currency, oldest first."""
    statement = (
        select(PricePoint)
        .where(PricePoint.item_id == item.id)
        .order_by(col(PricePoint.recorded_at).asc())
    )
    if item.currency is not None:
        statement = statement.where(PricePoint.currency == item.currency)
    return list(session.exec(statement).all())


def get_price_history(session: Session, item: WishlistItem) -> PriceHistoryPublic:
    """Price history for the graph, starting at the price the item was added at.

    Readings only exist from the first check onwards, which for items that
    predate tracking is long after they were wishlisted. The graph should
    still start where the item's story starts, so the price it was added at
    is prepended as a point at its add date.
    """
    points = [
        PricePointPublic(
            recorded_at=p.recorded_at, price_cents=p.price_cents, source=p.source
        )
        for p in get_price_points(session, item)
    ]

    added_at = _aware(item.added_at)
    first_reading = _aware(points[0].recorded_at) if points else None
    original = item.original_price_cents
    if (
        original is not None
        and added_at is not None
        and (first_reading is None or first_reading - added_at > ADDED_POINT_MIN_GAP)
    ):
        points.insert(
            0,
            PricePointPublic(
                recorded_at=added_at,
                price_cents=original,
                source=PricePointSource.ADDED,
            ),
        )

    return PriceHistoryPublic(
        item_id=item.id,
        current_price_cents=item.price_cents,
        tracking=tracking_to_public(item),
        points=points,
    )


def get_items_due_for_check(
    session: Session, now: datetime | None = None, limit: int = 50
) -> list[WishlistItem]:
    """Items that should be checked and haven't been for ~a day.

    Tracking is automatic: any wishlisted item with a product link is a
    candidate, whether or not we've ever managed to read a price from it -
    the check itself is what establishes eligibility. Items the owner
    explicitly turned off are excluded until the owner retries them.

    Items paused after repeated failures are still retried, every few days,
    because stores come back and sold-out products return. Only a link that
    no longer opens the product waits for the owner.
    """
    now = now or _utcnow()
    cutoff = now - timedelta(hours=CHECK_INTERVAL_HOURS)
    paused_cutoff = now - timedelta(days=PAUSED_RETRY_DAYS)
    paused_at = col(WishlistItem.price_tracking_paused_at)
    checked_at = col(WishlistItem.price_checked_at)
    reason = col(WishlistItem.price_check_reason)
    can_recover = reason.not_in([r.value for r in NEEDS_NEW_LINK])
    statement = (
        select(WishlistItem)
        .where(WishlistItem.status == WishlistItemStatus.WISHLISTED)
        .where(col(WishlistItem.product_url).isnot(None))
        .where(WishlistItem.price_tracking_disabled_by_user.is_(False))  # type: ignore[union-attr]
        .where(
            or_(
                and_(
                    paused_at.is_(None),
                    or_(checked_at.is_(None), checked_at < cutoff),
                ),
                and_(paused_at.isnot(None), checked_at < paused_cutoff, can_recover),
            )
        )
        .order_by(col(WishlistItem.price_checked_at).asc().nulls_first())
        .limit(limit)
    )
    return list(session.exec(statement).all())


# =============================================================================
# Commands
# =============================================================================


def _ensure_trackable(item: WishlistItem) -> None:
    if not item.product_url:
        raise ValidationError("Add a product link first.")
    if item.status != WishlistItemStatus.WISHLISTED:
        raise ValidationError("Only wishlisted items are tracked.")


async def enable_tracking(session: Session, item: WishlistItem) -> WishlistItem:
    """Turn tracking on, verifying live that we can read the page's price.

    Raises:
        ValidationError: with a user-friendly reason when it can't be enabled.
    """
    _ensure_trackable(item)
    assert item.product_url  # for type checkers; _ensure_trackable checked it

    try:
        observation = await observe_item_price(item)
    except PriceCheckFailed as e:
        logger.info("Could not enable price tracking for %s: %s", item.id, e.technical)
        item.price_check_reason = e.reason.value
        item.price_check_error = e.message[:500]
        session.add(item)
        session.commit()
        raise ValidationError(e.message)

    price_cents = observation.price_cents
    now = _utcnow()
    try:
        _settle_currency(session, item, observation)
    except PriceCheckFailed as e:
        raise ValidationError(e.message)
    if item.price_verified_at is None or item.original_price_cents is None:
        # First time we see a price for this page - it becomes the baseline.
        if not is_price_plausible(price_cents, item.price_cents):
            raise ValidationError(
                f"{format_cents(price_cents, item.currency)} is too far from this "
                "item's price to trust. Check the link points at the exact product."
            )
        if price_cents != item.price_cents:
            item.previous_price_cents = item.price_cents
            item.price_cents = price_cents
            item.price_changed_at = now
        seed_tracking(session, item, observation, now)
    else:
        # Re-enabling: treat like a normal check but stay quiet about changes.
        try:
            apply_price_observation(
                session,
                item,
                observation,
                PricePointSource.INITIAL,
                now,
                notify=False,
            )
        except PriceCheckFailed as e:
            raise ValidationError(e.message)
        item.price_tracking_enabled = True
        item.price_tracking_paused_at = None

    item.price_tracking_disabled_by_user = False
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def restart_tracking(session: Session, item: WishlistItem) -> WishlistItem:
    """Forget every reading and take the price back to what it was added at.

    The escape hatch for an item whose price went wrong before we could
    tell a product page from a category listing. Nothing here is a
    preference - tracking stays on and the next check starts a clean
    record - so it is deliberately separate from turning tracking off.
    """
    for point in session.exec(
        select(PricePoint).where(PricePoint.item_id == item.id)
    ).all():
        session.delete(point)

    if item.original_price_cents is not None:
        item.price_cents = item.original_price_cents
    item.lowest_price_cents = item.price_cents
    item.previous_price_cents = None
    item.price_changed_at = None
    item.price_check_failures = 0
    item.price_check_error = None
    item.price_check_reason = None
    item.price_verified_title = None
    item.price_tracking_paused_at = None
    if not item.price_tracking_disabled_by_user:
        item.price_tracking_enabled = True

    session.add(item)
    session.commit()
    session.refresh(item)
    return item


def disable_tracking(session: Session, item: WishlistItem) -> WishlistItem:
    """Turn tracking off. History is kept so it can be turned back on."""
    item.price_tracking_enabled = False
    item.price_tracking_paused_at = None
    item.price_tracking_disabled_by_user = True
    item.price_check_error = None
    item.price_check_reason = None
    item.price_check_failures = 0
    session.add(item)
    session.commit()
    session.refresh(item)
    return item


async def check_item_price(
    session: Session,
    item: WishlistItem,
    source: PricePointSource = PricePointSource.SCHEDULED,
    notify: bool = True,
) -> PriceCheckResultPublic:
    """Run one price check for an item and persist the result.

    Never raises for fetch problems - failures are recorded on the item and
    reported in the returned result.
    """
    now = _utcnow()
    previous_price = item.price_cents
    previous_currency = item.currency

    try:
        observation = await observe_item_price(
            item, patient=source == PricePointSource.SCHEDULED
        )
        outcome = apply_price_observation(
            session, item, observation, source, now, notify=notify
        )
    except PriceCheckFailed as e:
        paused = record_check_failure(
            session, item, e.message, e.reason, now, notify=notify
        )
        session.commit()
        session.refresh(item)
        logger.info(
            "Price check failed for %s (%s): %s", item.id, e.reason.value, e.technical
        )
        message = e.message
        if paused:
            message += " Tracking is paused."
        return PriceCheckResultPublic(
            outcome=PriceCheckOutcome.FAILED,
            message=message,
            reason=e.reason,
            checked_at=now,
            previous_price_cents=previous_price,
            tracking=tracking_to_public(item),
        )

    session.commit()
    session.refresh(item)

    price = format_cents(item.price_cents, item.currency)
    previous = format_cents(previous_price, item.currency)
    if outcome == PriceCheckOutcome.UNCHANGED:
        same = item.currency == previous_currency or item.price_cents == previous_price
        message = f"{'Still' if same else 'Now'} {price}"
    elif outcome == PriceCheckOutcome.DROPPED:
        message = f"Dropped to {price} from {previous}"
    else:
        message = f"Up to {price} from {previous}"

    return PriceCheckResultPublic(
        outcome=outcome,
        message=message,
        checked_at=now,
        price_cents=item.price_cents,
        previous_price_cents=previous_price,
        tracking=tracking_to_public(item),
    )


def manual_check_wait_seconds(item: WishlistItem, now: datetime | None = None) -> int:
    """Seconds until the next manual check is allowed (0 = allowed now)."""
    now = now or _utcnow()
    last = _aware(item.price_checked_at)
    if last is None:
        return 0
    allowed_at = last + timedelta(minutes=MANUAL_CHECK_COOLDOWN_MINUTES)
    return max(0, int((allowed_at - now).total_seconds()))
