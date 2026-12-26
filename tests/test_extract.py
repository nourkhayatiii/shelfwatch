from types import SimpleNamespace

import pytest

from shelfwatch import extract
from shelfwatch.models import ProductFields

GOOD = dict(title="Lamp", brand=None, price=49.0, list_price=None, currency="USD",
            in_stock=True, rating=None, review_count=None)


@pytest.mark.parametrize("text, value", [
    ("1,299.00", 1299), ("1.299,00", 1299), ("1\u202f299,00", 1299), ("1.299", 1299),
    ("49.9", 49.9), ("12", 12), ("", None),
])
def test_parse_number(text, value):
    assert extract.parse_number(text) == value


def test_json_ld_inside_a_graph_with_text_numbers():
    html = """<script type="application/ld+json">{"@graph": [{"@type": "WebPage"},
      {"@type": ["Product"], "name": "Lamp", "brand": "Lumora",
       "offers": [{"price": "1299.00", "priceCurrency": "EUR", "availability": "https://schema.org/OutOfStock"}],
       "aggregateRating": {"ratingValue": "4,5", "reviewCount": "1,204"}}]}</script>"""
    p = extract.from_json_ld(html)
    assert (p.price, p.in_stock, p.rating, p.review_count) == (1299, False, 4.5, 1204)


def test_a_price_that_is_not_on_the_page_is_flagged():
    page = "Lamp\n$49.00, 4.9 out of 5"
    assert extract.check(ProductFields(**GOOD), page) == []
    assert extract.check(ProductFields(**{**GOOD, "price": 1.0}), page) == ["price does not appear on the page"]


def fake_claude(stop_reason, parsed):
    calls = []

    def parse(**kwargs):
        calls.append(kwargs)
        return SimpleNamespace(stop_reason=stop_reason, parsed_output=parsed)

    return SimpleNamespace(messages=SimpleNamespace(parse=parse), calls=calls)


def test_claude_gets_clean_text_and_the_prompt():
    client = fake_claude("end_turn", ProductFields(**GOOD))
    got = extract.from_claude("<script>x()</script><h1>Lamp</h1><del>$60</del> $49.00", "v2", client)
    assert got.price == 49
    sent = client.calls[0]["messages"][0]["content"]
    assert "x()" not in sent and "[crossed out: $60]" in sent


def test_an_incomplete_claude_answer_is_an_error():
    with pytest.raises(extract.ExtractionError):
        extract.from_claude("<h1>Lamp</h1>", "v2", fake_claude("max_tokens", None))
