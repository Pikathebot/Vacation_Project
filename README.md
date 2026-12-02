# India Airfare Price Index

A working prototype for SIH26056. APIx tracks comparable public domestic economy fare quotes across 12 directional routes. The dashboard and all exports use **Synthetic demo data**. It covers one year, 1 February 2026 to 31 January 2027, with festival and holiday peaks (Holi, summer holidays, Durga Puja, Diwali, Christmas and New Year), a monsoon lull, Friday and Sunday premiums, and a gradual upward trend. The seasonal calendar is `SEASONS` in `airfare/collector.py`. The experimental index supports CPI analysis. India’s official CPI continues to be published by MoSPI.

## Run on Windows

From the project directory in PowerShell, install the dependencies once. Python 3.10 or newer is required.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m playwright install chromium --only-shell
.\Run-Demo.ps1
```

If Chrome is already installed, set `$env:APX_BROWSER_CHANNEL = 'chrome'` before launching to use it in place of the Chromium download. Once dependencies are installed, collection and dashboard use require only localhost. Open [the dashboard](http://127.0.0.1:8765/) or [the API documentation](http://127.0.0.1:8765/docs). To change the port, use `-Port`. To replay the fixture history, use `-Reseed`. Set `APX_DB` to use a different SQLite file.

### Five-minute walkthrough

1. Compare the daily, weekly, and monthly headline views. Show index values and download the selected series as CSV.
2. Switch to the T+21 CPI comparison and choose a directional route. The T+21 series uses the same methodology with a separate horizon.
3. Use **Synthetic scenarios** to compare the flat market, a uniform 20% rise, and a festival spike. The headline should read 100, 120, and 105, respectively. In **What moved the index**, open the fare breakdown for DEL–BOM at T+7.
4. Select **Cheaper fare disappears** to see the fixed-reference median rise while matched-flight Jevons stays flat. Select **Aggregator outage** to see both results suppressed at 50% coverage.
5. Open the API docs and inspect the JSON index, basket, scenarios, and date-level explanation endpoints.

The [PowerPoint](presentation/India%20Airfare%20Price%20Index.pptx) includes citations and screenshots. To regenerate it, leave the seeded server running and execute `.\.venv\Scripts\python.exe presentation/build_deck.py`. Use `--url` when the demo is on another port.

### Optional real-data pilot

Create a [FlightAPI trial key](https://api.flightapi.io/register), set it locally, and run the pilot from the project directory:

```powershell
$secret = Read-Host 'FlightAPI key' -AsSecureString
$env:FLIGHTAPI_KEY = [System.Net.NetworkCredential]::new('', $secret).Password
try {
    .\.venv\Scripts\python.exe -m airfare.live_pilot
} finally {
    Remove-Item Env:FLIGHTAPI_KEY
}
```

The pilot makes up to three one-way DEL–BOM searches, one each at T+7, T+21, and T+30, at two credits per search. It prints the number of nonstop offers and the lowest displayed price. Compare example quotes against the final payable price before treating the API amount as an all-in fare. Run with `--save` only if your access terms permit retention. It writes separate files under `data/flightapi_pilot/`. [One-way API documentation](https://www.flightapi.io/documentation/oneway-trip-api/) · [FlightAPI terms](https://www.flightapi.io/terms-and-privacy/)

To retry only T+30, use `python -m airfare.live_pilot --horizon 30` with the key set in the same PowerShell session. If FlightAPI returns a structured error, the pilot prints its message with the key and URLs removed.

For the official backtest, request the SIH26056 route basket and PSD weights from MoSPI and request any existing route-direction-by-month average domestic fare records from DGCA. Ask for the period, cabin and fee coverage, passenger counts if available, and whether the month corresponds to booking or departure.

### Optional daily demo collection

`Register-DemoCollection.ps1` installs a Windows Task Scheduler job for 09:00 IST (03:30 UTC). By default it uses Playwright Chromium. Use `-UseEdge` to use installed Microsoft Edge. The job invokes `python -m airfare.cli --today`, which writes today's synthetic fixture observations to SQLite. For a single run, use that module directly with the virtual environment’s Python. Unregister the job with `Unregister-ScheduledTask -TaskName 'APIx Demo Collection'`.

## Method and validation

- The headline basket uses six city pairs in both directions and the T+1, T+7, T+15, T+30, and T+45 horizons. It splits weights equally across directions and horizons, then across the two source/carrier/fare-product cells per route and horizon. Prices are one-adult, one-way nonstop economy quotes with mandatory charges in INR. Original fixture captures and normalized quotes are retained. Unknown components remain null, and one valid quote per source and itinerary is kept.
- The reference window is 1–28 February 2026. Divide the daily median total for a matched cell by its reference median and multiply by 100. Average available source relatives within each route and horizon, then average covered route/horizon groups with equal basket weights. Coverage counts each matched cell against its original fixed weight, before averaging. Flag prices at least triple or at most one-third of their reference median for review, while retaining valid prices. Publish when coverage is at least 80%. Weekly (Monday–Sunday) and monthly values average published daily readings and require at least 80% of all calendar days in the period. Suppressed results are null in JSON and blank in CSV.
- The short Jevons comparison is an experimental day-to-day link. Within each route, horizon, source, carrier, and fare-product cell, take the geometric mean of the payable price ratios of flights present on both dates. Average the cell links within each route and horizon, then average those groups, using the same 80% basket-cell threshold. A missed day creates a gap in the day-to-day comparison. The fixed-reference index remains the headline. Contributions compare each group's weighted deviation from 100 with the previous published day **only when that day is the previous calendar day**. Otherwise, they use the reference level as the comparison.
- Run `.\.venv\Scripts\python.exe -m pytest -q` to verify the browser-to-database pipeline, hand-calculated index values, retries, fare normalization, suppressed periods and API/CSV agreement. The deck build separately checks dashboard/API/CSV agreement in Chromium and captures the screenshots.
- **Prototype validation complete. DGCA backtest pending.** Obtain at least 30 historical quote observation days, verified PSD weights, and compatible DGCA monthly average fares. Match route directions, month, and the fare basis before comparing monthly aggregates. Report the matched route-month count, basket coverage, price differences in INR, and monthly index differences if both series can share a base. Cite the underlying datasets and their editions. `python -m airfare.backtest dgca.csv --db live.sqlite3` produces the route-month comparison from a CSV with `route`, `month` (YYYY-MM) and `average_fare_inr` columns. Runs against fixture data are labelled as not a validated backtest.
- The dashboard's lead-time curve reports arc elasticity between neighbouring booking windows, d ln(fare) / d ln(days before departure), in the hover and in `/api/v1/snapshot`.
- Any live collector must route every page load through `airfare.polite.PoliteGate`. The gate obeys robots.txt and its Crawl-delay (minimum 10 seconds per site) and treats an unreachable robots.txt as a full disallow. It stops the source on HTTP 403/429 or a CAPTCHA or bot check. Challenges are never bypassed.

For an optional Duffel connectivity check, supply a test token in the `DUFFEL_TEST_TOKEN` environment variable and run `.\.venv\Scripts\python.exe -m airfare.duffel_sandbox` with internet access. It searches DEL–BOM at T+21 and prints the number of test offers. The demo database remains synthetic. [Duffel test mode](https://duffel.com/docs/api/overview/test-mode)

For a future live pilot, capture permitted sources in a separate database and replace prototype weights only with a versioned set. Cached Aviasales prices and public tariff sheets can support source research. [MoSPI CPI release](https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=2227012&lang=2&reg=48) · [Expert Group report](https://mospi.gov.in/uploads/documents/documents/1770882257889-Expert_Group_Report_CPI.pdf) · [SIH26056 archive](https://sih2026.vuce.in/ps/SIH26056) · [DGCA tariff monitoring](https://www.pib.gov.in/PressReleasePage.aspx?PRID=1810467&lang=2&reg=48)
