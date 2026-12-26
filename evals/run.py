"""Score an extractor on labelled pages.

  python evals/run.py rules              free baseline
  python evals/run.py v1 v2              two Claude prompts, side by side (needs a key)
  python evals/run.py v2 --min 0.95      fail if the score is lower (for CI)

The loop: run, read the wrong fields, change the prompt in a new file, run again.
"""
import argparse
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))

from shelfwatch import config, extract  # noqa: E402
from shelfwatch.models import ProductFields  # noqa: E402

FIELDS = list(ProductFields.model_fields)


def same(expected, got) -> bool:
    if isinstance(expected, str) and isinstance(got, str):
        return " ".join(expected.lower().split()) == " ".join(got.lower().split())
    if isinstance(expected, bool) or isinstance(got, bool) or expected is None or got is None:
        return expected is got
    return abs(expected - got) < 0.005


def evaluate(name: str, golden: dict) -> dict:
    wrong, right = [], dict.fromkeys(FIELDS, 0)
    for page, case in golden.items():
        html = (HERE / "pages" / page).read_text("utf-8")
        try:
            got = extract.from_rules(html) if name == "rules" else extract.from_claude(html, name)
            got = got.model_dump()
        except extract.ServiceError as e:  # a bad key is not a bad prompt
            sys.exit(str(e))
        except extract.ExtractionError as e:  # counts as every field wrong
            got = dict.fromkeys(FIELDS, f"failed: {e}")
        for field in FIELDS:
            if same(case["expected"][field], got[field]):
                right[field] += 1
            else:
                wrong.append({"page": page, "trap": case["trap"], "field": field,
                              "expected": case["expected"][field], "got": got[field]})
    n = len(golden)
    return {"extractor": name, "model": None if name == "rules" else config.MODEL, "pages": n,
            "score": sum(right.values()) / (n * len(FIELDS)),
            "perfect_pages": n - len({w["page"] for w in wrong}),
            "fields": {f: right[f] / n for f in FIELDS}, "wrong": wrong}


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("extractors", nargs="+", help="'rules' or the name of a file in prompts/")
    p.add_argument("--min", type=float, default=0, help="lowest accepted score, 0 to 1")
    args = p.parse_args()
    for name in args.extractors:
        if name != "rules" and not (config.PROMPTS / f"{name}.txt").exists():
            p.error(f"no prompt named {name}")
    if set(args.extractors) != {"rules"} and not config.has_api_key():
        p.error("ANTHROPIC_API_KEY is needed for the Claude prompts")
    golden = json.loads((HERE / "golden.json").read_text("utf-8"))
    results = [evaluate(n, golden) for n in args.extractors]
    (HERE / "results").mkdir(exist_ok=True)
    for r in results:
        out = HERE / "results" / f"{r['extractor']}.json"
        out.write_text(json.dumps(r, indent=2, ensure_ascii=False), "utf-8")

    print(f"{'field':<14}" + "".join(f"{r['extractor']:>8}" for r in results))
    for f in FIELDS:
        print(f"{f:<14}" + "".join(f"{r['fields'][f]:>8.0%}" for r in results))
    print(f"{'ALL FIELDS':<14}" + "".join(f"{r['score']:>8.0%}" for r in results))
    print(f"{'perfect pages':<14}" + "".join(f"{r['perfect_pages']:>5}/{r['pages']}" for r in results))
    for r in results:
        print(f"\nWrong with {r['extractor']}:")
        for w in r["wrong"]:
            print(f"  {w['page']:<22} {w['field']:<13} expected {w['expected']!r}, got {w['got']!r}  [{w['trap']}]")
    return 0 if all(r["score"] >= args.min for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
