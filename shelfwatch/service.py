"""The operations behind the MCP tools, the command line and the demo."""
from datetime import datetime
from urllib.parse import quote, urljoin, urlsplit

from bs4 import BeautifulSoup

from . import extract
from .fetch import Fetcher, FetchError, Store
from .models import Change, Product, ProductFields, SearchHit
from .store import Database

MAX_SHOPIFY_PAGES = 4  # 250 products each


class Shelfwatch:
    def __init__(self, fetcher: Fetcher | None = None, db: Database | None = None):
        self.fetcher = fetcher or Fetcher()
        self.db = db or Database()

    # --- search ---
    def search(self, store: str, query: str, limit: int = 10) -> list[SearchHit]:
        s = self.fetcher.store_named(store)
        words = query.lower().split()
        if s.kind == "shopify":
            hits = [
                SearchHit(store=s.name, title=p["title"], url=f"{s.base_url}/products/{p['handle']}")
                for p in self._shopify_products(s)
                if all(w in p["title"].lower() for w in words)
            ]
            return hits[:limit]
        page_url = f"{s.base_url}/search?q={quote(query)}"
        soup = BeautifulSoup(self.fetcher.get(page_url).text, "html.parser")
        hits = []
        for a in soup.select("a[data-product], a.product-link"):
            hits.append(SearchHit(store=s.name, title=a.get_text(" ", strip=True),
                                  url=urljoin(page_url, a["href"])))
        return hits[:limit]

    # --- one product ---
    def product(self, url: str) -> Product:
        s = self.fetcher.store_for(url)
        if s.kind == "shopify":
            fields, method = self._shopify_product(s, url), "shopify"
            issues = extract.check(fields)
        else:
            fields, method, issues = extract.extract(self.fetcher.get(url).text)
        return Product(**fields.model_dump(), url=url, store=s.name, method=method,
                       needs_review=bool(issues), issues=issues)

    def read_page(self, url: str) -> str:
        return extract.page_text(self.fetcher.get(url).text)

    # --- monitoring ---
    def track(self, url: str, at: datetime | None = None) -> Product:
        p = self.product(url)
        self.db.track(url, p.store)
        self.db.save(p, at)
        return p

    def refresh(self, at: datetime | None = None) -> tuple[list[Change], dict[str, str]]:
        """Check every tracked product. One failing page does not stop the others."""
        changes, errors = [], {}
        for url in self.db.tracked():
            try:
                changes += self.db.save(self.product(url), at)
            except (FetchError, extract.ExtractionError) as e:
                errors[url] = str(e)
        return changes, errors

    # --- Shopify's public catalogue feed ---
    def _shopify_products(self, s: Store):
        for page in range(1, MAX_SHOPIFY_PAGES + 1):
            r = self.fetcher.get(f"{s.base_url}/products.json?limit=250&page={page}")
            batch = r.json().get("products", [])
            yield from batch
            if len(batch) < 250:
                return

    def _shopify_product(self, s: Store, url: str) -> ProductFields:
        handle = urlsplit(url).path.rstrip("/").rsplit("/", 1)[-1]
        for p in self._shopify_products(s):
            if p["handle"] == handle:
                v = p["variants"][0]
                was = v.get("compare_at_price")
                return ProductFields(
                    title=p["title"], brand=p.get("vendor"), price=float(v["price"]),
                    list_price=float(was) if was else None, currency=s.currency,
                    in_stock=any(x.get("available") for x in p["variants"]),
                    rating=None, review_count=None,
                )
        raise FetchError("This product is not in the store's catalogue feed.")
