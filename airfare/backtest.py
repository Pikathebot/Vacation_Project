"""Compare monthly collected fares with a DGCA route-month average-fare benchmark.

The benchmark CSV needs the columns route (for example DEL-BOM), month (YYYY-MM) and average_fare_inr.
"""
import argparse
import csv
import sys
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from statistics import median

from .basket import HEADLINE, PROVENANCE, SOURCES
from .scenarios import FIXTURE_VERSION
from .store import connect, database_path

MIN_OBSERVATION_DAYS = 30


def load_benchmark(path):
    with open(path, newline="", encoding="utf-8-sig") as handle:
        return {(row["route"].strip().upper(), row["month"].strip()): float(row["average_fare_inr"])
                for row in csv.DictReader(handle)}


def backtest(connection, benchmark):
    fares, days = defaultdict(list), defaultdict(set)
    marks = ",".join("?" * len(HEADLINE))
    for observed, route, total in connection.execute(
            f"SELECT observed, route, total FROM quotes WHERE horizon IN ({marks})", HEADLINE):
        fares[route, observed[:7]].append(total)
        days[route, observed[:7]].add(observed)
    rows = []
    for (route, month), dgca in sorted(benchmark.items()):
        if (route, month) in fares:
            apix = median(fares[route, month]) / 100
            rows.append({"route": route, "month": month, "observation_days": len(days[route, month]),
                         "apix_median_inr": round(apix, 2), "dgca_average_inr": dgca,
                         "difference_inr": round(apix - dgca, 2), "difference_pct": round(100 * (apix - dgca) / dgca, 2)})
    observation_days = len(set().union(*days.values())) if days else 0
    return {"observation_days": observation_days, "matched_route_months": len(rows),
            "benchmark_route_months": len(benchmark),
            "meets_minimum_days": observation_days >= MIN_OBSERVATION_DAYS and bool(rows), "rows": rows}


def is_synthetic(connection):
    if connection.execute("PRAGMA user_version").fetchone()[0] == FIXTURE_VERSION:
        return True
    sources = {row[0] for row in connection.execute("SELECT DISTINCT source FROM quotes")}
    return not sources - SOURCES.keys()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("benchmark", type=Path, help="DGCA route-month average-fare CSV.")
    parser.add_argument("--db", type=Path, default=None, help="Quote database (default: APX_DB or the demo database).")
    args = parser.parse_args()
    with closing(connect(args.db or database_path(), read_only=True)) as connection:
        result = backtest(connection, load_benchmark(args.benchmark))
        label = f"{PROVENANCE}: not a validated backtest" if is_synthetic(connection) else "Collected quotes"
    print(f"{label} | {result['observation_days']} observation days | "
          f"{result['matched_route_months']}/{result['benchmark_route_months']} route-months matched | "
          f"minimum {MIN_OBSERVATION_DAYS} days met: {result['meets_minimum_days']}", file=sys.stderr)
    writer = csv.DictWriter(sys.stdout, fieldnames=["route", "month", "observation_days", "apix_median_inr",
                                                    "dgca_average_inr", "difference_inr", "difference_pct"])
    writer.writeheader()
    writer.writerows(result["rows"])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
