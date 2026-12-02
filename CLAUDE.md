# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

India Airfare Price Index (APIx), a SIH26056 prototype. It collects fare quotes from local HTML fixtures with Playwright, stores them in SQLite, computes a fixed-reference price index, and serves it through a FastAPI JSON/CSV API and a Plotly dashboard. All data is **Synthetic demo data**. `AGENTS.md` holds the binding collection and methodology rules. Read it before you change a collector, the index, or exports.

## Commands (Windows, PowerShell)

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium --only-shell

.\Run-Demo.ps1                     # seed if needed, then serve at http://127.0.0.1:8765/ (-Port N, -Reseed)
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m pytest -q tests/test_pipeline.py::test_api_csv_and_calendar_periods
.\.venv\Scripts\python.exe -m airfare.cli --seed      # or --seed-if-needed | --today | --date YYYY-MM-DD
.\.venv\Scripts\python.exe presentation/build_deck.py # requires a running seeded server (--url to override)
```

The project has no linter or build step. Environment variables:
- `APX_DB` overrides the SQLite path (default `data/demo.sqlite3`).
- `APX_BROWSER_CHANNEL=chrome` (or `msedge`) uses an installed browser in place of the Playwright Chromium download.
- `FLIGHTAPI_KEY` and `DUFFEL_TEST_TOKEN` are only for the optional `airfare.live_pilot` and `airfare.duffel_sandbox` scripts. Those scripts never write to the demo database.

## Architecture

Data flows: `collector` → `store` → `index`/`explain` → `web` → `static/` dashboard and `presentation/build_deck.py`.

- **`basket.py`** is the single source of truth for routes (six pairs in both directions), horizons, sources, the reference window (1–28 Feb 2026), `DEMO_END`, the 0.8 coverage threshold, `VERSION`, and the `PROVENANCE` label. `HEADLINE` excludes T+21, which is a separate CPI-comparison view.
- **`scenarios.py`** maps demo-day offsets to the expected outcomes of the synthetic scenarios (flat 100, +20% → 120, festival spike → 105, outage → suppressed, cheaper fare disappears). `FIXTURE_VERSION` is stored as SQLite `PRAGMA user_version`. `cli --seed-if-needed` reseeds when it differs, and `FareIndex` exposes scenarios only when it matches. Bump it whenever fixture generation changes.
- **`collector.py`**: `fixture_day()` deterministically generates each day's offers, including the scenario perturbations. `HtmlCollector` injects that JSON into `fixtures/{airline,ota}.html`, renders the page in a real browser, and scrapes it with a per-source JS extractor. The two sources use deliberately different DOM shapes. `normalize()` and `parse_money()` convert rupee text to integer paise. `cli.collect` blocks all network routes so collection stays offline.
- **`store.py`**: there are two tables. `searches` holds one row per (day, route, horizon, source), with a status and the raw JSON. `quotes` holds normalized fares in paise. `save_source` validates the cell set and is idempotent on retries. Failed searches stay distinct from sold-out and unavailable ones.
- **`index.py`**: `FareIndex(connection)` loads all quotes inside one read transaction and computes reference medians per cell (route, horizon, source, carrier, product). It also provides daily, weekly, and monthly series with coverage-based suppression (`None`/blank when below 80%), the matched-flight Jevons comparison, and review flags for prices ≥3× or ≤⅓ of the reference median. `web.py`'s `load_index` caches one loaded `FareIndex` keyed on the database file's mtime and size. Each request gets a shallow copy with its own connection. A year of quotes takes about 1 s to load, so don't bypass the cache.
- **`explain.py`** handles per-day attribution ("What moved the index") and per-source fare breakdowns.
- **`web.py`** contains `create_app(path)`. The module-level `app` is used by uvicorn, and the tests call `create_app(tmp_db)`. The database opens read-only. Endpoints live under `/api/v1/` (index, index.csv, basket, scenarios, snapshot, collection-status, explain), and every response carries `METADATA` (provenance/version). The dashboard is static HTML/JS in `airfare/static/`, and Plotly is served from the installed package at `/plotly.js`. Fonts (Fraunces, Geist, Geist Mono, under the OFL) are bundled in `static/fonts`, so the dashboard needs no CDN. `presentation/build_deck.py` screenshots `#trend-section` and `.chart-grid` and checks the scenario chips, the `Monthly` radio, and the `#scenario-*`, `#fare-rows`, `#index-table` and `#export` elements. Keep those when you change the markup.
- **`polite.py`**: `PoliteGate.check(url)` must run before every live page load. It enforces robots.txt, Crawl-delay, and a stop on access challenges. No live collector uses it yet.
- **`backtest.py`**: compares route-month median payable fares with a DGCA average-fare CSV. It labels synthetic databases, and `METADATA["dgca_backtest"]` stays `"pending"` until real data exists.
- **`airfare/__init__.py`** points Playwright at `.venv/browsers` when that folder exists.
- **`tests/test_pipeline.py`** seeds a real database through Chromium in a module-scoped `seeded` fixture, so tests need Playwright Chromium installed. They check hand-calculated index values, suppression, retry idempotency, API/CSV agreement, and the scenario outcomes. `tests/test_live_pilot.py` mocks HTTP.

## Rules from AGENTS.md that are easy to miss

- Prices are one-adult, one-way, nonstop economy fares in INR. Totals include mandatory charges. Components are stored in paise, and unknown components stay null.
- Label fixture output **Synthetic demo data** in the dashboard and in every export. Keep test data and live data in separate datasets, and keep credentials out of logs, the database, and the repo.
- Before you change a collector, run the browser parser tests and regenerate the fixture demo (`cli --seed`).
- Before you change the index, verify these against the scenario truths: a hand-calculated result, weighted coverage, period suppression, retry behavior, and API/CSV/dashboard agreement.
- The DGCA backtest stays "pending" until validated historical quotes and a compatible benchmark exist.
