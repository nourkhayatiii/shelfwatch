"""Command line: python -m shelfwatch <command>"""
import argparse
import asyncio
import csv
import json
import sys
from datetime import timedelta

from . import config, demo_shop
from .fetch import FetchError
from .service import Shelfwatch
from .store import Database, now

DEMO_DAYS = 21


def demo(_):
    """Rebuild the database with three weeks of history from the demo stores."""
    if config.has_api_key():
        print("ANTHROPIC_API_KEY is set: the demo would make about 170 Claude calls.\n"
              "Unset it for this command to use the free rules instead.")
        return 1
    try:
        shop = demo_shop.start_in_background()
    except OSError:
        print("Port 8900 is in use. Stop 'python -m shelfwatch shop' first, then run the demo.")
        return 1
    db = Database()
    with db.db:
        for table in ("tracked", "snapshots", "changes"):
            db.db.execute(f"DELETE FROM {table}")
    app = Shelfwatch(db=db)
    start = now() - timedelta(days=DEMO_DAYS)
    for store in app.fetcher.stores:
        for hit in app.search(store.name, "", limit=50):
            app.track(hit.url, at=start)
    total = 0
    for day in range(1, DEMO_DAYS + 1):
        shop.day = day
        changes, errors = app.refresh(at=start + timedelta(days=day))
        total += len(changes)
        for url, message in errors.items():
            print("error", url, message)
    shop.shutdown()
    print(f"{len(db.tracked())} products tracked over {DEMO_DAYS} days, {total} changes found.\n")
    print("Price moves of 5% or more in the last 7 days:")
    for c in db.changes(7, 5):
        if c.field == "price":
            print(f"  {c.seen_at[:10]}  {c.store:<10} {c.title:<28} {c.old:>7} -> {c.new:>7}  {c.pct:+.1f}%")


def shop(args):
    print(f"Demo stores on http://127.0.0.1:8900/northmart/search?q= (day {args.day}). Ctrl+C to stop.")
    try:
        demo_shop.make_server(day=args.day).serve_forever()
    except KeyboardInterrupt:
        pass


def track(args):
    print(Shelfwatch().track(args.url).model_dump_json(indent=2))


def refresh(_):
    changes, errors = Shelfwatch().refresh()
    for c in changes:
        print(f"{c.store}: {c.title}: {c.field} {c.old} -> {c.new}")
    for url, message in errors.items():
        print(f"error: {url}: {message}", file=sys.stderr)
    print(f"{len(changes)} changes, {len(errors)} errors")
    return 1 if errors else 0


def export(args):
    db = Database()
    rows = [p.model_dump() for url in db.tracked() if (p := db.latest(url))]
    if not rows:
        print("Nothing tracked yet.")
        return 1
    with open(args.file, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=rows[0])
        w.writeheader()
        w.writerows({**r, "issues": "; ".join(r["issues"])} for r in rows)
    print(f"{len(rows)} products written to {args.file}")


def ask(args):
    if not config.has_api_key():
        print("Set ANTHROPIC_API_KEY first, or use the MCP server from Claude Desktop (see README).")
        return 1
    from .agent import run

    print(asyncio.run(run(args.question)))


def mcp_config(_):
    server = {"command": sys.executable, "args": ["-m", "shelfwatch.server"],
              "env": {"PYTHONPATH": str(config.ROOT)}}
    print(json.dumps({"mcpServers": {"shelfwatch": server}}, indent=2))


def main():
    p = argparse.ArgumentParser(prog="shelfwatch")
    sub = p.add_subparsers(required=True)

    def add(name, func, help):
        s = sub.add_parser(name, help=help)
        s.set_defaults(func=func)
        return s

    add("demo", demo, "reset the database and fill it with 3 weeks of demo history")
    add("shop", shop, "run the demo stores").add_argument("--day", type=int, default=DEMO_DAYS)
    add("track", track, "monitor one product URL").add_argument("url")
    add("refresh", refresh, "check every monitored product")
    add("export", export, "write the latest data to CSV").add_argument("file")
    add("ask", ask, "ask the Claude agent a question").add_argument("question")
    add("mcp-config", mcp_config, "print the settings for Claude Desktop")
    args = p.parse_args()
    try:
        return args.func(args) or 0
    except FetchError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
