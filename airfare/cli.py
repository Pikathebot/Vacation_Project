import argparse
import os
import sys
from contextlib import closing
from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from playwright.sync_api import Error, sync_playwright

from .basket import DEMO_END, HORIZONS, ROUTES, START, days
from .collector import COLLECTORS
from .scenarios import FIXTURE_VERSION
from .store import connect, database_path, save_source

IST = ZoneInfo("Asia/Kolkata")


def collect(path, start, end, refresh=False):
    failures = 0
    with sync_playwright() as playwright:
        channel = os.environ.get("APX_BROWSER_CHANNEL")
        browser = playwright.chromium.launch(channel=channel) if channel else playwright.chromium.launch()
        try:
            page = browser.new_page()
            page.route("**/*", lambda route: route.abort())  # fixture collection is offline
            for day in days(start, end):
                for collector in COLLECTORS:
                    timestamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
                    try:
                        results = collector.collect(page, day)
                        if len(results) != len(ROUTES) * len(HORIZONS):
                            raise ValueError("Incomplete set of search cards")
                    except (Error, ValueError) as exc:
                        print(f"{day} {collector.source}: {exc}", file=sys.stderr)
                        results = []
                        failures += 1
                    save_source(path, day, collector.source, timestamp, results, replace_fixture_failures=refresh)
        finally:
            browser.close()
    return failures


def seed(path, if_needed=False):
    if if_needed and path.is_file():
        with closing(connect(path, read_only=True)) as db:
            if db.execute("PRAGMA user_version").fetchone()[0] == FIXTURE_VERSION:
                return 0
    failures = collect(path, START, DEMO_END, refresh=True)
    if not failures:
        with closing(connect(path)) as db:
            db.execute(f"PRAGMA user_version = {FIXTURE_VERSION}")
    return failures


def main():
    parser = argparse.ArgumentParser(description="Collect Synthetic demo data only.")
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--seed", action="store_true", help="Collect the one-year fixture history.")
    action.add_argument("--seed-if-needed", action="store_true", help="Upgrade an older fixture history.")
    action.add_argument("--date", type=date.fromisoformat, help="Collect fixtures on a specified date.")
    action.add_argument("--today", action="store_true", help="Collect fixtures for today's IST date.")
    args = parser.parse_args()
    day = args.date or datetime.now(IST).date()
    if args.seed_if_needed:
        return int(bool(seed(database_path(), if_needed=True)))
    start, end = (START, DEMO_END) if args.seed else (day, day)
    failures = seed(database_path()) if args.seed else collect(database_path(), start, end)
    print(f"Synthetic demo data | {start} to {end} | {failures} collector failures | {database_path()}")
    return int(bool(failures))


if __name__ == "__main__":
    raise SystemExit(main())
