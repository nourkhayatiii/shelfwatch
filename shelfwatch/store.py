"""SQLite storage: tracked URLs, one snapshot per check, and the changes between them."""
import json
import sqlite3
from datetime import datetime, timedelta, timezone

from . import config
from .models import Change, PricePoint, Product

SCHEMA = """
CREATE TABLE IF NOT EXISTS tracked (url TEXT PRIMARY KEY, store TEXT, added_at TEXT);
CREATE TABLE IF NOT EXISTS snapshots (
  id INTEGER PRIMARY KEY, url TEXT, taken_at TEXT, price REAL, in_stock INTEGER, data TEXT);
CREATE TABLE IF NOT EXISTS changes (
  id INTEGER PRIMARY KEY, url TEXT, store TEXT, title TEXT, field TEXT,
  old TEXT, new TEXT, pct REAL, seen_at TEXT);
CREATE INDEX IF NOT EXISTS snap_url ON snapshots (url, taken_at);
"""
WATCHED = ("price", "list_price", "in_stock", "title")


def now() -> datetime:
    return datetime.now(timezone.utc)


def stamp(t: datetime) -> str:
    return t.astimezone(timezone.utc).isoformat(timespec="seconds")


def diff(old: dict, new: Product, at: str) -> list[Change]:
    """A missing value is an extraction gap, not a change."""
    out = []
    for field in WATCHED:
        a, b = old.get(field), getattr(new, field)
        if a is None or b is None or a == b:
            continue
        pct = round((b - a) / a * 100, 1) if field == "price" and a else None
        out.append(Change(url=new.url, store=new.store, title=new.title, field=field,
                          old=str(a), new=str(b), pct=pct, seen_at=at))
    return out


class Database:
    def __init__(self, path=None):
        path = path or config.DB_FILE
        if str(path) != ":memory:":
            config.Path(path).parent.mkdir(parents=True, exist_ok=True)
        # The MCP server may run tools in worker threads.
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.db.row_factory = sqlite3.Row
        self.db.executescript(SCHEMA)

    def track(self, url: str, store: str) -> None:
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO tracked VALUES (?,?,?)", (url, store, stamp(now())))

    def tracked(self) -> list[str]:
        return [r["url"] for r in self.db.execute("SELECT url FROM tracked ORDER BY store, url")]

    def latest(self, url: str) -> Product | None:
        r = self.db.execute(
            "SELECT data FROM snapshots WHERE url=? ORDER BY taken_at DESC, id DESC LIMIT 1", (url,)
        ).fetchone()
        return Product(**json.loads(r["data"])) if r else None

    def last_known(self, url: str) -> dict:
        """Latest non-empty value of each watched field, so one bad check hides nothing."""
        known = {}
        for r in self.db.execute(
            "SELECT data FROM snapshots WHERE url=? ORDER BY taken_at DESC, id DESC LIMIT 30", (url,)
        ):
            data = json.loads(r["data"])
            for field in WATCHED:
                if field not in known and data.get(field) is not None:
                    known[field] = data[field]
            if len(known) == len(WATCHED):
                break
        return known

    def save(self, p: Product, at: datetime | None = None) -> list[Change]:
        """Store a snapshot and return what changed since the previous one."""
        t = stamp(at or now())
        changes = diff(self.last_known(p.url), p, t)
        with self.db:
            self.db.execute(
                "INSERT INTO snapshots (url, taken_at, price, in_stock, data) VALUES (?,?,?,?,?)",
                (p.url, t, p.price, p.in_stock, p.model_dump_json()),
            )
            self.db.executemany(
                "INSERT INTO changes (url, store, title, field, old, new, pct, seen_at) "
                "VALUES (:url,:store,:title,:field,:old,:new,:pct,:seen_at)",
                [c.model_dump() for c in changes],
            )
        return changes

    def changes(self, days: int = 7, min_price_pct: float = 0) -> list[Change]:
        rows = self.db.execute(
            "SELECT url, store, title, field, old, new, pct, seen_at FROM changes "
            "WHERE seen_at >= ? AND (pct IS NULL OR ABS(pct) >= ?) ORDER BY seen_at DESC, id DESC",
            (stamp(now() - timedelta(days=days)), min_price_pct),
        )
        return [Change(**dict(r)) for r in rows]

    def history(self, url: str) -> list[PricePoint]:
        rows = self.db.execute(
            "SELECT taken_at, price, in_stock FROM snapshots WHERE url=? ORDER BY taken_at, id", (url,)
        )
        return [PricePoint(**dict(r)) for r in rows]
