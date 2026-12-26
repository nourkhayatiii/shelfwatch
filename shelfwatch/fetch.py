"""Polite fetching: only configured stores, robots.txt respected, one request at a time.

The agent passes URLs to this module, so the allowlist also stops a page (or a
confused model) from sending the server to an internal or unrelated address.
"""
import json
import time
from dataclasses import dataclass
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from . import config

USER_AGENT = "ShelfwatchBot/0.1"
LOCAL_HOSTS = {"127.0.0.1", "localhost"}


class FetchError(Exception):
    """The page can't or mustn't be fetched. The message is safe to show the agent."""


@dataclass(frozen=True)
class Store:
    name: str
    kind: str  # "html" or "shopify"
    base_url: str
    currency: str


def load_stores() -> list[Store]:
    return [Store(**s) for s in json.loads(config.STORES_FILE.read_text("utf-8"))]


class Fetcher:
    def __init__(self, stores=None, client=None, delay=1.0):
        self.stores = load_stores() if stores is None else stores
        self.client = client or httpx.Client(
            timeout=15, headers={"User-Agent": USER_AGENT}, follow_redirects=False
        )
        self.delay = delay
        self._robots: dict[str, RobotFileParser] = {}
        self._last: dict[str, float] = {}

    def store_named(self, name: str) -> Store:
        for s in self.stores:
            if s.name == name:
                return s
        raise FetchError(f"Unknown store '{name}'. Known: {', '.join(s.name for s in self.stores)}")

    def store_for(self, url: str) -> Store:
        u = urlsplit(url)
        for s in self.stores:
            b = urlsplit(s.base_url)
            prefix = b.path.rstrip("/") + "/"
            if (u.scheme, u.netloc) == (b.scheme, b.netloc) and u.path.startswith(prefix):
                if ".." not in u.path and "%2e" not in u.path.lower():
                    return s
        raise FetchError("This URL is not in a configured store. Add the store to stores.json first.")

    def get(self, url: str) -> httpx.Response:
        self.store_for(url)
        if not self._allowed(url):
            raise FetchError("robots.txt does not allow this page.")
        r = self._request(url)
        if r.is_redirect:
            raise FetchError(f"The page redirects to {r.headers.get('location')}; not followed.")
        if r.status_code in (403, 429):
            raise FetchError(f"The store refused the request ({r.status_code}). Stop and try much later.")
        if r.status_code != 200:
            raise FetchError(f"The store answered {r.status_code}.")
        return r

    def _allowed(self, url: str) -> bool:
        u = urlsplit(url)
        origin = f"{u.scheme}://{u.netloc}"
        if origin not in self._robots:
            rules = RobotFileParser()
            r = self._request(origin + "/robots.txt")
            if r.status_code == 200:
                rules.parse(r.text.splitlines())
            elif 400 <= r.status_code < 500:
                rules.allow_all = True
            else:
                raise FetchError("robots.txt could not be read, so the page was not fetched.")
            self._robots[origin] = rules
        return self._robots[origin].can_fetch(USER_AGENT, url)

    def _request(self, url: str) -> httpx.Response:
        host = urlsplit(url).hostname
        if host not in LOCAL_HOSTS:  # no need to be gentle with the demo shop
            wait = self._last.get(host, 0) + self.delay - time.monotonic()
            if wait > 0:
                time.sleep(wait)
            self._last[host] = time.monotonic()
        try:
            return self.client.get(url)
        except httpx.HTTPError as e:
            raise FetchError(f"Could not reach {host}: {type(e).__name__}. Is the shop running?") from e
