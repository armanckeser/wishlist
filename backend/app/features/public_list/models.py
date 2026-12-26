"""What a visitor without an account sees on a public wishlist."""

import uuid

from sqlmodel import Field, SQLModel


class PublicListItem(SQLModel):
    id: uuid.UUID
    title: str
    price_cents: int
    currency: str | None = None
    image_url: str | None
    product_url: str | None


class PublicList(SQLModel):
    owner_name: str
    items: list[PublicListItem]


class PublicGiftRequest(SQLModel):
    gifter_display_name: str | None = Field(default=None, max_length=100)
    gift_message: str | None = Field(default=None, max_length=500)
