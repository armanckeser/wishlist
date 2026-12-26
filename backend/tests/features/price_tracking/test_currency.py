"""A currency or parsing change is never reported as a price drop."""

import pytest
from pydantic import ValidationError
from sqlmodel import Session

from app.features.notification.models import NotificationType
from app.features.price_tracking.models import PriceCheckOutcome, PricePointSource
from app.features.price_tracking.service import (
    PriceCheckFailed,
    PriceObservation,
    apply_price_observation,
    get_price_history,
)
from app.features.url_parser.strategies import parse_price_to_cents
from app.features.users.models import User
from app.features.wishlist_item.models import (
    WishlistItem,
    WishlistItemCreate,
    WishlistItemUpdate,
)
from app.features.wishlist_item.service import (
    create_wishlist_item,
    update_wishlist_item,
)
from tests.features.price_tracking.test_service import notifications_for
from tests.utils.user import create_random_user


def make_item(
    session: Session, user: User, price_cents: int, currency: str | None
) -> WishlistItem:
    return create_wishlist_item(
        session,
        WishlistItemCreate(
            title="Troy and Abed mug",
            price_cents=price_cents,
            currency=currency,
            product_url="https://example.com/mug",
            price_from_url=True,
        ),
        user.id,
    )


def make_old_item(
    session: Session, user: User, price_cents: int, label: str | None
) -> WishlistItem:
    """An item from before currencies were stored: only its readings may have one."""
    item = make_item(session, user, price_cents, label)
    item.currency = None
    session.add(item)
    session.commit()
    return item


def check(
    session: Session, item: WishlistItem, price_cents: int, currency: str | None
) -> PriceCheckOutcome:
    outcome = apply_price_observation(
        session,
        item,
        PriceObservation(price_cents, currency),
        PricePointSource.SCHEDULED,
    )
    session.commit()
    return outcome


def assert_no_drop_shown(session: Session, user: User, item: WishlistItem) -> None:
    assert notifications_for(session, user) == []
    assert item.previous_price_cents is None
    assert item.original_price_cents == item.price_cents
    assert item.lowest_price_cents == item.price_cents
    prices = {p.price_cents for p in get_price_history(session, item).points}
    assert prices == {item.price_cents}


@pytest.mark.parametrize("label", [None, "EUR"])
@pytest.mark.parametrize(
    ("text", "old_reading"),
    [
        ("68,00 €", 680_000),
        ("1.299,00 €", 129),
        ("1 299,00 €", 12_990_000),
        ("1'299.00 €", 100),
        ("89,9 €", 89_900),
    ],
)
def test_misread_price_is_corrected_quietly(
    session: Session, text: str, old_reading: int, label: str | None
) -> None:
    user = create_random_user(session)
    item = make_old_item(session, user, old_reading, label)
    price_cents, currency = parse_price_to_cents(text)
    assert price_cents is not None

    assert check(session, item, price_cents, currency) == PriceCheckOutcome.UNCHANGED

    assert (item.price_cents, item.currency) == (price_cents, "EUR")
    assert_no_drop_shown(session, user, item)


@pytest.mark.parametrize("label", [None, "USD"])
def test_old_dollar_item_read_in_euros_is_not_a_drop(
    session: Session, label: str | None
) -> None:
    user = create_random_user(session)
    item = make_old_item(session, user, 10_000, label)

    assert check(session, item, 9_200, "EUR") == PriceCheckOutcome.UNCHANGED

    assert item.currency == "EUR"
    assert_no_drop_shown(session, user, item)


def test_shop_switching_currency_and_back(session: Session) -> None:
    user = create_random_user(session)
    item = make_item(session, user, 10_000, "USD")

    assert check(session, item, 9_200, "EUR") == PriceCheckOutcome.UNCHANGED
    assert_no_drop_shown(session, user, item)

    # The dollar readings were kept, so the dollar graph picks up where it was.
    assert check(session, item, 10_000, "USD") == PriceCheckOutcome.UNCHANGED
    assert_no_drop_shown(session, user, item)
    assert len(get_price_history(session, item).points) == 2


def test_price_without_a_currency_is_not_compared_to_euros(session: Session) -> None:
    user = create_random_user(session)
    item = make_item(session, user, 10_000, "EUR")

    with pytest.raises(PriceCheckFailed):
        check(session, item, 9_000, None)
    assert item.price_cents == 10_000
    assert check(session, item, 10_000, None) == PriceCheckOutcome.UNCHANGED
    assert len(get_price_history(session, item).points) == 2


@pytest.mark.parametrize("stated", ["USD", None])
def test_old_dollar_item_still_reports_a_real_drop(
    session: Session, stated: str | None
) -> None:
    user = create_random_user(session)
    item = make_old_item(session, user, 10_000, None)

    assert check(session, item, 8_000, stated) == PriceCheckOutcome.DROPPED
    assert item.original_price_cents == 10_000
    assert len(get_price_history(session, item).points) == 2


def test_old_euro_item_keeps_history_and_reports_in_euros(session: Session) -> None:
    user = create_random_user(session)
    item = make_old_item(session, user, 10_000, "EUR")

    assert check(session, item, 8_000, "EUR") == PriceCheckOutcome.DROPPED

    assert len(get_price_history(session, item).points) == 2
    [note] = notifications_for(session, user)
    assert note.notification_type == NotificationType.PRICE_DROP
    assert "€80 (was €100, -20%)" in note.message


def test_editing_to_another_currency_is_not_a_drop(session: Session) -> None:
    user = create_random_user(session)
    item = make_item(session, user, 10_000, "USD")

    item = update_wishlist_item(
        session,
        item.id,
        WishlistItemUpdate(price_cents=9_200, currency="EUR"),
        user.id,
    )

    assert item.currency == "EUR"
    assert_no_drop_shown(session, user, item)


def test_editing_the_title_keeps_the_currency(session: Session) -> None:
    user = create_random_user(session)
    item = make_item(session, user, 10_000, "EUR")
    item = update_wishlist_item(
        session, item.id, WishlistItemUpdate(title="Mug"), user.id
    )
    assert item.currency == "EUR"


def test_a_made_up_currency_is_refused() -> None:
    with pytest.raises(ValidationError):
        WishlistItemCreate(title="Mug", price_cents=100, currency="e1")
