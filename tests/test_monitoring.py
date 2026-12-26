import pytest

from shelfwatch import demo_shop
from shelfwatch.fetch import FetchError


def test_all_three_store_types_match_the_shop(app):
    for store in ("northmart", "bazario", "pinecart"):
        hit = app.search(store, "kettle")[0]
        truth = demo_shop.offer(store, "brew-kettle", 0)
        p = app.product(hit.url)
        assert (p.price, p.in_stock, p.brand) == (truth["price"], truth["stock"], "Hearthly")


def test_refresh_reports_exactly_the_real_price_changes(app, shop):
    for store in ("northmart", "bazario", "pinecart"):
        for hit in app.search(store, "", 50):
            app.track(hit.url)
    assert app.refresh() == ([], {})
    shop.day = 6
    changes, errors = app.refresh()
    found = {(c.store, float(c.old), float(c.new)) for c in changes if c.field == "price"}
    expected = set()
    for store in demo_shop.MARKUP:
        for handle in demo_shop.BY_HANDLE:
            a, b = (demo_shop.offer(store, handle, d)["price"] for d in (0, 6))
            if a != b:
                expected.add((store, a, b))
    assert found == expected and expected and not errors


def test_a_change_is_still_seen_after_a_check_without_a_price(app):
    p = app.track(app.search("northmart", "kettle")[0].url)
    assert app.db.save(p.model_copy(update={"price": None})) == []
    change = app.db.save(p.model_copy(update={"price": p.price * 2}))[0]
    assert (change.field, change.pct) == ("price", 100.0)


def test_one_broken_page_does_not_stop_the_refresh(app):
    good = app.search("northmart", "kettle")[0].url
    app.track(good)
    gone = good.replace("brew-kettle", "deleted")
    app.db.track(gone, "northmart")
    changes, errors = app.refresh()
    assert list(errors) == [gone]


@pytest.mark.parametrize("bad", [
    "http://169.254.169.254/latest/meta-data/", "file:///etc/passwd", "http://127.0.0.1:1/northmart/p/x",
])
def test_other_addresses_are_refused(app, bad):
    with pytest.raises(FetchError, match="not in a configured store"):
        app.product(bad)


def test_paths_cannot_escape_and_robots_is_respected(app):
    base = app.fetcher.stores[0].base_url
    with pytest.raises(FetchError):
        app.product(base + "/../secret")
    with pytest.raises(FetchError, match="robots.txt"):
        app.product(base + "/account")
