"""Turn a page into ProductFields. Cheapest reliable method first:

1. json-ld : schema.org data that many shops publish. Free and exact.
2. claude  : for pages without it, if ANTHROPIC_API_KEY is set.
3. rules   : simple patterns, no key needed. Always flagged for review.
"""
import json
import re

from bs4 import BeautifulSoup

from . import config
from .models import ProductFields

MAX_CHARS = 12_000
SYMBOLS = {"$": "USD", "€": "EUR", "£": "GBP"}
# "1 299,00" (space every three digits), or digits with dots and commas
NUMBER = r"\d{1,3}(?:[ \u00a0\u202f]\d{3})+(?:[.,]\d{1,2})?|\d[\d.,]*\d|\d"
MONEY = re.compile(rf"([$€£])\s?({NUMBER})|({NUMBER})\s?([$€£])")


class ExtractionError(Exception):
    """This page could not be turned into a product."""


class ServiceError(ExtractionError):
    """The Claude API itself failed (key, quota, network), not the page."""


def parse_number(text: str) -> float | None:
    """'1,299.00', '1.299,00' and '1 299,00' all give 1299.0."""
    s = re.sub(r"[^\d.,]", "", text).strip(".,")
    if not s:
        return None
    last = max(s.rfind("."), s.rfind(","))
    if last >= 0 and len(s) - last - 1 in (1, 2):
        whole, cents = s[:last], s[last + 1 :]
    else:
        whole, cents = s, "0"
    return float(re.sub(r"[.,]", "", whole) + "." + cents)


def page_text(html: str) -> str:
    """Visible text only, with crossed-out prices marked, to keep the prompt small."""
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup(["script", "style", "noscript", "svg", "template"]):
        tag.decompose()
    for tag in soup(["s", "del", "strike"]):
        tag.string = f"[crossed out: {tag.get_text(' ', strip=True)}]"
    for tag in soup.select("[data-rating], [aria-label]"):
        label = tag.get("aria-label")
        if label and label not in tag.get_text():
            tag.append(f" ({label})")
    lines = (re.sub(r"[ \t]+", " ", x).strip() for x in soup.get_text("\n").splitlines())
    return "\n".join(x for x in lines if x)[:MAX_CHARS]


# --- 1. schema.org -----------------------------------------------------------

def from_json_ld(html: str) -> ProductFields | None:
    soup = BeautifulSoup(html, "html.parser")
    for tag in soup.find_all("script", type="application/ld+json"):
        try:
            data = json.loads(tag.string or "")
        except json.JSONDecodeError:
            continue
        for node in _nodes(data):
            kind = node.get("@type")
            if kind == "Product" or (isinstance(kind, list) and "Product" in kind):
                fields = _from_node(node)
                if fields.title and fields.price is not None:
                    return fields
    return None


def _nodes(data):
    if isinstance(data, list):
        for item in data:
            yield from _nodes(item)
    elif isinstance(data, dict):
        yield data
        yield from _nodes(data.get("@graph", []))


def _from_node(node: dict) -> ProductFields:
    offer = node.get("offers") or {}
    if isinstance(offer, list):
        offer = offer[0] if offer else {}
    brand = node.get("brand")
    rating = node.get("aggregateRating") or {}
    stock = str(offer.get("availability") or "").rsplit("/", 1)[-1].lower()
    price = offer.get("price", offer.get("lowPrice"))
    reviews = rating.get("reviewCount", rating.get("ratingCount"))
    return ProductFields(
        title=node.get("name"),
        brand=brand.get("name") if isinstance(brand, dict) else brand,
        price=parse_number(str(price)) if price is not None else None,
        list_price=None,
        currency=offer.get("priceCurrency"),
        in_stock={"instock": True, "limitedavailability": True, "outofstock": False,
                  "soldout": False, "discontinued": False}.get(stock),
        rating=parse_number(str(rating.get("ratingValue") or "")),
        review_count=int(re.sub(r"\D", "", str(reviews or "")) or 0) if reviews is not None else None,
    )


# --- 2. Claude ---------------------------------------------------------------

def from_claude(html: str, prompt_version: str | None = None, client=None) -> ProductFields:
    import anthropic
    from pydantic import ValidationError

    client = client or anthropic.Anthropic()
    system = (config.PROMPTS / f"{prompt_version or config.PROMPT_VERSION}.txt").read_text("utf-8")
    try:
        response = client.messages.parse(
            model=config.MODEL,
            max_tokens=4096,
            system=system,
            messages=[{"role": "user", "content": f"<page>\n{page_text(html)}\n</page>"}],
            output_format=ProductFields,
        )
    except anthropic.APIError as e:
        raise ServiceError(f"Claude API error: {e}") from e
    except ValidationError as e:  # for example JSON cut off by max_tokens
        raise ExtractionError("Claude's answer did not match the product template") from e
    if response.stop_reason != "end_turn" or response.parsed_output is None:
        raise ExtractionError(f"Claude did not return a product (stop reason: {response.stop_reason})")
    return response.parsed_output


# --- 3. rules ----------------------------------------------------------------

def from_rules(html: str) -> ProductFields:
    soup = BeautifulSoup(html, "html.parser")
    title = soup.find("h1")
    text = page_text(html)
    old = re.search(r"\[crossed out: ([^\]]*)\]", text)
    prices = MONEY.search(re.sub(r"\[crossed out: [^\]]*\]", "", text))
    was = MONEY.search(old.group(1)) if old else None
    brand = re.search(r"(?:Brand|by)[:\s]+([A-Z][\w-]+)", text)
    rating = re.search(r"(\d[.,]\d)\s*(?:/|out of)\s*5", text)
    reviews = re.search(r"([\d.,]+)\s+(?:reviews|ratings)", text)
    low = text.lower()
    out = any(w in low for w in ("out of stock", "sold out", "unavailable"))
    available = any(w in low for w in ("in stock", "add to cart"))
    return ProductFields(
        title=title.get_text(" ", strip=True) if title else None,
        brand=brand.group(1) if brand else None,
        price=_amount(prices),
        list_price=_amount(was),
        currency=SYMBOLS[prices.group(1) or prices.group(4)] if prices else None,
        in_stock=False if out else True if available else None,
        rating=parse_number(rating.group(1)) if rating else None,
        review_count=int(re.sub(r"\D", "", reviews.group(1)) or 0) if reviews else None,
    )


def _amount(match) -> float | None:
    return parse_number(match.group(2) or match.group(3)) if match else None


# --- choosing and checking ---------------------------------------------------

def extract(html: str) -> tuple[ProductFields, str, list[str]]:
    """Returns the fields, the method used and any issues that need a human look."""
    fields = from_json_ld(html)
    if fields:
        return fields, "json-ld", check(fields)
    if config.has_api_key():
        fields = from_claude(html)
        return fields, "claude", check(fields, page_text(html))
    fields = from_rules(html)
    return fields, "rules", ["simple rules used, no ANTHROPIC_API_KEY", *check(fields)]


def check(f: ProductFields, text: str | None = None) -> list[str]:
    issues = []
    if not f.title:
        issues.append("no title found")
    if f.price is None:
        issues.append("no price found")
    elif f.price <= 0:
        issues.append("price is not positive")
    if f.price and f.list_price and f.list_price < f.price:
        issues.append("list price is below the price")
    if f.rating is not None and not 0 <= f.rating <= 5:
        issues.append("rating is outside 0-5")
    if text is not None and f.price is not None:
        # A model can invent a number; one printed on the page can be traced.
        seen = {parse_number(n) for n in re.findall(NUMBER, text)}
        if f.price not in seen:
            issues.append("price does not appear on the page")
    return issues
