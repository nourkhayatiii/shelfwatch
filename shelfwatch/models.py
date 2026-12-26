"""The product template: every source is converted to this one shape."""
from pydantic import BaseModel, Field


class ProductFields(BaseModel):
    """What an extractor returns. None means "the page does not say"."""

    title: str | None = Field(description="Product name, without shop name or slogans")
    brand: str | None = Field(description="Manufacturer or brand")
    price: float | None = Field(description="Price to pay now for one unit")
    list_price: float | None = Field(description="Crossed-out previous price, if any")
    currency: str | None = Field(description="ISO 4217 code, such as USD or EUR")
    in_stock: bool | None = Field(description="True if it can be ordered now")
    rating: float | None = Field(description="Average rating out of 5")
    review_count: int | None = Field(description="Number of reviews")


class Product(ProductFields):
    """A product as stored and as returned by the MCP tools."""

    url: str
    store: str
    method: str = Field(description="shopify, json-ld, claude or rules")
    needs_review: bool = False
    issues: list[str] = []


class SearchHit(BaseModel):
    store: str
    title: str
    url: str


class Change(BaseModel):
    url: str
    store: str
    title: str | None
    field: str
    old: str
    new: str
    pct: float | None = Field(default=None, description="Change in percent, for prices")
    seen_at: str


class PricePoint(BaseModel):
    taken_at: str
    price: float | None
    in_stock: bool | None
