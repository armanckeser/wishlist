"""A public wishlist, readable and giftable by anyone with its link."""

import uuid

from fastapi import APIRouter, HTTPException
from sqlmodel import col, select

from app.api.deps import SessionDep
from app.features.public_list.models import (
    PublicGiftRequest,
    PublicList,
    PublicListItem,
)
from app.features.users.models import User, WishlistVisibility
from app.features.wishlist_item.models import WishlistItem, WishlistItemStatus
from app.features.wishlist_item.service import mark_as_gifted
from app.shared.models import Message

router = APIRouter(prefix="/public/lists", tags=["public-list"])


def _public_owner(session: SessionDep, user_id: uuid.UUID) -> User:
    owner = session.get(User, user_id)
    if not owner or owner.wishlist_visibility != WishlistVisibility.PUBLIC:
        # Same answer for "no such list" and "private list".
        raise HTTPException(status_code=404, detail="List not found")
    return owner


@router.get("/{user_id}", response_model=PublicList)
def read_public_list(session: SessionDep, user_id: uuid.UUID) -> PublicList:
    owner = _public_owner(session, user_id)
    items = session.exec(
        select(WishlistItem)
        .where(
            WishlistItem.owner_id == owner.id,
            WishlistItem.status == WishlistItemStatus.WISHLISTED,
        )
        .order_by(col(WishlistItem.added_at).desc())
    ).all()
    return PublicList(
        owner_name=owner.full_name or "Someone",
        items=[
            PublicListItem.model_validate(item, from_attributes=True) for item in items
        ],
    )


@router.post("/{user_id}/items/{item_id}/gift", response_model=Message)
def gift_public_item(
    session: SessionDep,
    user_id: uuid.UUID,
    item_id: uuid.UUID,
    request: PublicGiftRequest,
) -> Message:
    owner = _public_owner(session, user_id)
    item = session.get(WishlistItem, item_id)
    if not item or item.owner_id != owner.id:
        raise HTTPException(status_code=404, detail="Item not found")
    if item.status != WishlistItemStatus.WISHLISTED:
        raise HTTPException(status_code=409, detail="Someone already got this one")
    mark_as_gifted(
        session,
        item,
        gifter_id=None,
        gift_message=request.gift_message,
        gifter_display_name=request.gifter_display_name,
    )
    return Message(message="Marked as gifted")
