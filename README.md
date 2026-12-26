# Shelfwatch

An MCP server and a Claude agent that collect product data from online stores, convert it to one template, and report price and stock changes.

![CI](../../actions/workflows/ci.yml/badge.svg)
![Tableau de bord](screenshots/dashboard.png)
```mermaid
flowchart LR
  A[Claude Desktop or agent.py] -->|MCP tools| B[server.py]
  B --> C[fetch.py<br/>allowlist, robots.txt, delay]
  C --> D{Page type}
  D -->|Shopify feed| F[Product template]
  D -->|schema.org data| F
  D -->|plain HTML| E[Claude structured output<br/>or rules without a key]
  E --> G[Checks: price on page, ranges] --> F
  F --> H[(SQLite snapshots)] --> I[Changes, history, dashboard]
```

## Try it (no API key needed)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -e .[dev]

python -m shelfwatch demo          # 24 products, 3 stores, 3 weeks of history
streamlit run dashboard.py
pytest
```

The three stores are invented and run on your machine (`demo_shop.py`), so the demo is repeatable and touches no real site.

## Use it from Claude Desktop

1. `python -m shelfwatch mcp-config` prints the settings. Copy the `shelfwatch` entry into `claude_desktop_config.json` (Settings > Developer > Edit Config) and restart the app.
2. Run `python -m shelfwatch shop` in a terminal and leave it open.
3. Ask: *Which store has the cheapest kettle today? Did any price move more than 15% this week?*

With an API key, the same thing works in the terminal: `python -m shelfwatch ask "..."`.

## MCP tools

| Tool | What it does |
|---|---|
| `list_stores`, `search_products` | Find products and their URLs |
| `get_product` | Price, stock, brand and rating, in one template |
| `read_page` | Visible text, to check a doubtful product |
| `track_product`, `refresh_tracked` | Monitor products and find changes |
| `get_changes`, `price_history` | Query what is stored, without contacting the stores |

## Evaluation loop

`evals/pages` holds 20 small product pages written by hand. Most contain one trap: a monthly price shown first, `1.299,00 €`, a sponsored product above the real one, a Canadian dollar, text that gives orders to the model. `golden.json` holds the right answers.

```bash
python evals/run.py rules          # free baseline: 84% of fields, price right on 55% of pages
python evals/run.py v1 v2          # two Claude prompts (needs ANTHROPIC_API_KEY, 40 calls)
```

Each wrong field is printed with its trap. Change the prompt in a new file under `prompts/`, run again, compare. CI fails if the baseline drops.

| Extractor | Fields correct | Price correct | Perfect pages |
|---|---|---|---|
| rules | 84% | 55% | 5/20 |
| Claude, prompt v1 | not run yet | | |
| Claude, prompt v2 | not run yet | | |

## Design choices

- **Cheapest reliable method first.** Claude is called only when a page has no structured data.
- **Numbers are traced.** A price that is not printed on the page is marked `needs_review`.
- **Missing is not changed.** If one check fails to read a price, the next one compares with the last known price.
- **Pages are untrusted.** The server only opens stores in `stores.json`, does not follow redirects, and the prompts treat page text as data.

## Real stores

Add them to `stores.json`: `"shopify"` for stores that publish `/products.json`, `"html"` for others (their search page may need its own selector in `service.py`). Read each store's terms first. Amazon and Walmart restrict scraping, so use their official APIs or a licensed data provider.

## Limits

Invented stores and small hand-written pages are easier than real ones. Only the first Shopify variant's price is kept. There is no scheduler: run `python -m shelfwatch refresh` from cron or Task Scheduler.

Default model: `claude-sonnet-5-6`, changed with `SHELFWATCH_MODEL`.
