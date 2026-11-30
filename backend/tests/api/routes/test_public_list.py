from datetime import datetime, timezone

from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.config import settings
from app.core.security import get_password_hash
from app.features.users.models import WishlistVisibility
from app.features.wishlist_item.models import WishlistItemCreate, WishlistItemStatus
from app.features.wishlist_item.service import create_wishlist_item
from tests.utils.user import create_random_user, user_authentication_headers
from tests.utils.utils import random_email

API = f"{settings.API_V1_STR}/public/lists"


def _owner_with_items(db: Session, visibility: WishlistVisibility):
    owner = create_random_user(db)
    owner.full_name = "Alex"
    owner.wishlist_visibility = visibility
    db.add(owner)
    db.commit()
    kept = create_wishlist_item(
        session=db,
        item_create=WishlistItemCreate(title="Scarf", price_cents=4500),
        owner_id=owner.id,
    )
    bought = create_wishlist_item(
        session=db,
        item_create=WishlistItemCreate(title="Already bought", price_cents=100),
        owner_id=owner.id,
    )
    bought.status = WishlistItemStatus.PURCHASED
    bought.purchased_at = datetime.now(timezone.utc)
    db.add(bought)
    db.commit()
    return owner, kept


def test_private_list_is_not_found(client: TestClient, db: Session) -> None:
    owner, _ = _owner_with_items(db, WishlistVisibility.PRIVATE)
    assert client.get(f"{API}/{owner.id}").status_code == 404


def test_public_list_shows_only_wishlisted_items(
    client: TestClient, db: Session
) -> None:
    owner, kept = _owner_with_items(db, WishlistVisibility.PUBLIC)
    r = client.get(f"{API}/{owner.id}")
    assert r.status_code == 200
    body = r.json()
    assert body["owner_name"] == "Alex"
    assert [i["id"] for i in body["items"]] == [str(kept.id)]
    assert "description" not in body["items"][0]


def test_visitor_gift_shows_on_owner_list(client: TestClient, db: Session) -> None:
    owner, kept = _owner_with_items(db, WishlistVisibility.PUBLIC)
    password = "owner-password"
    owner.email = random_email()
    owner.hashed_password = get_password_hash(password)
    db.add(owner)
    db.commit()

    url = f"{API}/{owner.id}/items/{kept.id}/gift"
    r = client.post(url, json={"gifter_display_name": "Aunt May"})
    assert r.status_code == 200
    assert client.post(url, json={}).status_code == 409

    headers = user_authentication_headers(
        client=client, email=owner.email, password=password
    )
    r = client.get(f"{settings.API_V1_STR}/wishlist/", headers=headers)
    assert r.status_code == 200
    gifted = [i for i in r.json()["data"] if i["id"] == str(kept.id)][0]
    assert gifted["status"] == "gifted"
    assert gifted["bought_by_id"] is None
    assert gifted["gifter_display_name"] == "Aunt May"
