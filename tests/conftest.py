import pytest

from shelfwatch import demo_shop
from shelfwatch.fetch import Fetcher, Store
from shelfwatch.service import Shelfwatch
from shelfwatch.store import Database


@pytest.fixture(autouse=True)
def no_key(monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)  # tests never call the real API


@pytest.fixture
def shop():
    server = demo_shop.start_in_background(port=0)  # any free port
    yield server
    server.shutdown()
    server.server_close()


@pytest.fixture
def app(shop):
    base = f"http://127.0.0.1:{shop.server_address[1]}"
    stores = [Store("northmart", "html", base + "/northmart", "USD"),
              Store("bazario", "html", base + "/bazario", "USD"),
              Store("pinecart", "shopify", base + "/pinecart", "USD")]
    return Shelfwatch(Fetcher(stores), Database(":memory:"))
