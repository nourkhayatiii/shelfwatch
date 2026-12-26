"""Three small invented stores on localhost, so everything runs without touching a real site.

northmart : HTML with schema.org data        (the easy case)
bazario   : messy HTML without structured data (needs Claude or rules)
pinecart  : a Shopify-style products.json feed

Prices depend only on the product, the store and the day, so runs are repeatable.
"""
import json
import random
import threading
from html import escape
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

PRODUCTS = [
    # handle, title, brand, base price
    ("arc-desk-lamp", "Arc LED Desk Lamp", "Lumora", 49.0),
    ("fold-desk-lamp", "Fold Travel Desk Lamp", "Lumora", 29.0),
    ("drift-headphones", "Drift Wireless Headphones", "Sonvey", 129.0),
    ("pulse-earbuds", "Pulse Earbuds", "Sonvey", 59.0),
    ("brew-kettle", "Brew Gooseneck Kettle 1L", "Hearthly", 74.0),
    ("grind-coffee-mill", "Grind Coffee Mill", "Hearthly", 95.0),
    ("trail-bottle", "Trail Steel Bottle 750ml", "Oakrun", 24.0),
    ("summit-backpack", "Summit Backpack 28L", "Oakrun", 110.0),
]
BY_HANDLE = {p[0]: p for p in PRODUCTS}
MARKUP = {"northmart": 1.0, "bazario": 0.94, "pinecart": 1.06}


def offer(store: str, handle: str, day: int) -> dict:
    """Prices drift in steps: a product keeps its price until its next step."""
    base = BY_HANDLE[handle][3] * MARKUP[store]
    rng = random.Random(f"{store}/{handle}")
    price, stock = base, True
    for _ in range(day):
        roll = rng.random()
        if not stock:
            stock = roll < 0.4  # back in stock after two or three days
        elif roll < 0.10:
            price = base * rng.choice([0.8, 0.88, 0.92])
        elif roll < 0.18:
            price = base * rng.choice([1.0, 1.05])
        elif roll < 0.23:
            stock = False
    price = max(1, round(price)) - 0.01
    list_price = round(base) - 0.01
    return {"price": round(price, 2), "stock": stock,
            "was": round(list_price, 2) if price < list_price else None,
            "rating": round(3.6 + rng.random() * 1.3, 1), "reviews": rng.randint(12, 2400)}


def northmart_page(p, o) -> str:
    handle, title, brand, _ = p
    data = {"@context": "https://schema.org", "@type": "Product", "name": title,
            "brand": {"@type": "Brand", "name": brand},
            "offers": {"@type": "Offer", "price": f"{o['price']:.2f}", "priceCurrency": "USD",
                       "availability": "https://schema.org/" + ("InStock" if o["stock"] else "OutOfStock")},
            "aggregateRating": {"@type": "AggregateRating", "ratingValue": o["rating"],
                                "reviewCount": o["reviews"]}}
    return (f"<html><head><title>{escape(title)}</title>"
            f"<script type='application/ld+json'>{json.dumps(data)}</script></head>"
            f"<body><h1>{escape(title)}</h1><p>${o['price']:.2f}</p></body></html>")


def bazario_page(p, o) -> str:
    _, title, brand, _ = p
    was = f"<del>${o['was']:.2f}</del> " if o["was"] else ""
    stock = "In stock. Ships tomorrow <button>Add to cart</button>" if o["stock"] else "Currently out of stock"
    return (f"<html><body><nav>Bazario</nav><h1>{escape(title)}</h1><div>by {brand}</div>"
            f"<div class='x9'>{was}<b>${o['price']:.2f}</b></div>"
            f"<div>or 4 payments of ${o['price'] / 4:.2f}</div><div>{stock}</div>"
            f"<div>{o['rating']} out of 5 - {o['reviews']:,} reviews</div>"
            f"<aside>Sponsored: Glow Bulb Pack $12.99</aside></body></html>")


def pinecart_feed(day: int) -> dict:
    items = []
    for i, (handle, title, brand, _) in enumerate(PRODUCTS, 1):
        o = offer("pinecart", handle, day)
        items.append({"id": i, "title": title, "handle": handle, "vendor": brand,
                      "variants": [{"id": i * 10, "title": "Default Title", "price": f"{o['price']:.2f}",
                                    "compare_at_price": f"{o['was']:.2f}" if o["was"] else None,
                                    "available": o["stock"]}]})
    return {"products": items}


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        url = urlsplit(self.path)
        parts = [x for x in url.path.split("/") if x]
        query = parse_qs(url.query)
        day = self.server.day
        if parts == ["robots.txt"]:
            return self.send("User-agent: *\nDisallow: /northmart/account\n", "text/plain")
        if parts == ["pinecart", "products.json"]:
            first_page = query.get("page", ["1"])[0] == "1"
            feed = pinecart_feed(day) if first_page else {"products": []}
            return self.send(json.dumps(feed), "application/json")
        if len(parts) == 2 and parts[0] in ("northmart", "bazario") and parts[1] == "search":
            words = query.get("q", [""])[0].lower().split()
            links = "".join(f"<li><a class='product-link' href='/{parts[0]}/p/{h}'>{escape(t)}</a></li>"
                            for h, t, _, _ in PRODUCTS if all(w in t.lower() for w in words))
            return self.send(f"<html><body><ul>{links}</ul></body></html>")
        if len(parts) == 3 and parts[1] == "p" and parts[2] in BY_HANDLE:
            page = {"northmart": northmart_page, "bazario": bazario_page}.get(parts[0])
            if page:
                return self.send(page(BY_HANDLE[parts[2]], offer(parts[0], parts[2], day)))
        self.send("<h1>Not found</h1>", status=404)

    def do_POST(self):
        if self.path == "/_demo/next-day":
            self.server.day += 1
            return self.send(json.dumps({"day": self.server.day}), "application/json")
        self.send("not found", status=404)

    def send(self, body: str, kind="text/html", status=200):
        raw = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *args):
        pass


def make_server(port=8900, day=0) -> ThreadingHTTPServer:
    server = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    server.day = day
    return server


def start_in_background(port=8900, day=0) -> ThreadingHTTPServer:
    server = make_server(port, day)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
