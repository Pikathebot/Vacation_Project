# India Airfare Price Index

## Working in this repository

- Use the installed graphify skill at `~/.Codex/skills/graphify/SKILL.md` before any other work when the user types `/graphify`.
- Locate symbols with `rg` before reading long files. Read roughly 50 lines of context at a time for files over about 200 lines.
- `airfare/` contains collection, storage, index computation, HTTP endpoints, and dashboard assets. `tests/` verifies the pipeline. `presentation/` contains the editable presentation and its build script.
- On Windows, create a virtual environment with `python -m venv .venv`, install with `.\.venv\Scripts\python.exe -m pip install -r requirements.txt`, and install Chromium with `.\.venv\Scripts\python.exe -m playwright install chromium --only-shell`. Run `.\Run-Demo.ps1` from PowerShell. Test with `.\.venv\Scripts\python.exe -m pytest -q`.

## Collection and publication

- The two default collectors use original local HTML fixtures. Record source, collection time, observed date, flight identity, fare product, booking horizon, and availability. Retain the raw fixture observations alongside normalized quotes where source terms allow raw retention.
- Before enabling an external source, document its permitted collection, retention, reporting, and rate limits. Respect applicable robots directives and stop on access challenges. Keep test and live quotes in separate datasets. Use environment variables for credentials and keep them out of logs, the database, and source control.
- Quote one adult, one-way nonstop economy in INR. Include mandatory charges in total payable fare and retain disclosed components in paise. Keep sold-out, unavailable, failed, and unattempted searches distinct. Keep retries idempotent and retain legitimate price spikes with a review flag.
- Keep the reference period, basket version, weights, and coverage rules explicit. Keep T+21 separate from the headline basket. Label fixture output **Synthetic demo data** in the dashboard and all exports. Keep the DGCA backtest pending until validated historical quotes and a compatible benchmark exist.
- Before changing a collector, run its browser parser tests and regenerate the fixture demo. Before changing the index, check a hand-calculated result, weighted coverage and period suppression, retry behavior, and API, CSV, and dashboard agreement.
