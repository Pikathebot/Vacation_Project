from calendar import monthrange
from collections import defaultdict
from datetime import timedelta
from math import log
from statistics import mean, median

from .basket import COVERAGE, HEADLINE, HORIZONS, REFERENCE_END, ROUTES, SOURCES, START, days
from .scenarios import FIXTURE_VERSION, presets


def bucket(day, frequency):
    if frequency == "weekly":
        start = day - timedelta(days=day.weekday())
        return start, start + timedelta(days=6)
    if frequency == "monthly":
        return day.replace(day=1), day.replace(day=monthrange(day.year, day.month)[1])
    return day, day


def summarize(coverage, values):
    return round(mean(values), 4) if coverage >= COVERAGE and values else None


def is_flagged(price, baseline):
    return baseline is not None and (price >= 3 * baseline or 3 * price <= baseline)


class FareIndex:
    def __init__(self, connection):
        self.connection = connection
        # A read transaction keeps bounds, quotes, and collection status consistent.
        connection.execute("BEGIN")
        self.last = connection.execute("SELECT max(observed) FROM searches").fetchone()[0]
        self.scenarios = presets() if connection.execute("PRAGMA user_version").fetchone()[0] == FIXTURE_VERSION else []
        self.prices = defaultdict(list)
        self.flights = defaultdict(dict)
        self.reference = defaultdict(list)
        first, last = START.isoformat(), REFERENCE_END.isoformat()
        for row in connection.execute("SELECT * FROM quotes ORDER BY observed"):
            cell = row["route"], row["horizon"], row["source"], row["carrier"], row["product"]
            observed, total = row["observed"], row["total"]
            self.prices[observed, cell].append(total)
            self.flights[observed, cell][row["flight"]] = row
            if first <= observed <= last:
                self.reference[cell].append(total)
        self.baselines = {cell: median(prices) for cell, prices in self.reference.items()}

    def matched_cell(self, observed, cell):
        prices = self.prices.get((observed, cell))
        baseline = self.baselines.get(cell)
        if not prices or not baseline:
            return None, 0
        flagged = sum(is_flagged(price, baseline) for price in prices)
        return 100 * median(prices) / baseline, flagged

    def daily(self, day, routes, horizons):
        values, observed_cells, flagged = [], 0, 0
        for route in routes:
            for horizon in horizons:
                relatives = []
                for source, (carrier, product) in SOURCES.items():
                    cell = route, horizon, source, carrier, product
                    relative, flags = self.matched_cell(day.isoformat(), cell)
                    if relative is not None:
                        relatives.append(relative)
                        flagged += flags
                if relatives:
                    observed_cells += len(relatives)
                    values.append(mean(relatives))
        coverage = observed_cells / (len(routes) * len(horizons) * len(SOURCES))
        return coverage, summarize(coverage, values), flagged

    def series(self, start, end, frequency, routes=ROUTES, view="headline"):
        horizons = HEADLINE if view == "headline" else (21,)
        periods = defaultdict(list)
        for day in days(start, end):
            periods[bucket(day, frequency)].append(self.daily(day, routes, horizons))
        result = []
        for (first, last), readings in sorted(periods.items()):
            valid = [value for _, value, _ in readings if value is not None]
            expected_days = (last - first).days + 1
            day_coverage = len(valid) / expected_days
            cell_coverage = sum(coverage for coverage, _, _ in readings) / expected_days
            result.append({
                "start": first,
                "end": last,
                "index": summarize(day_coverage, valid),
                "cell_coverage": round(cell_coverage, 4),
                "day_coverage": round(day_coverage, 4),
                "publishable_days": len(valid),
                "expected_days": expected_days,
                "flagged_quotes": sum(flagged for _, _, flagged in readings),
            })
        return result

    def snapshot(self, day):
        heatmap = []
        for route in ROUTES:
            for horizon in HEADLINE:
                coverage, value, flagged = self.daily(day, (route,), (horizon,))
                heatmap.append({"route": route, "horizon": horizon, "index": value,
                                "coverage": coverage, "flagged_quotes": flagged})
        lead, previous = [], None
        observed_day = day.isoformat()
        for horizon in HORIZONS:
            cells = [median(prices) for (observed, cell), prices in self.prices.items()
                     if observed == observed_day and cell[1] == horizon]
            coverage = len(cells) / (len(ROUTES) * len(SOURCES))
            fare = median(cells) / 100 if coverage >= COVERAGE else None
            # Arc elasticity of fare to lead time against the next shorter window: d ln(fare) / d ln(days).
            elasticity = (round(log(fare / previous["fare_inr"]) / log(horizon / previous["horizon"]), 4)
                          if fare and previous and previous["fare_inr"] else None)
            previous = {"horizon": horizon, "fare_inr": fare, "coverage": coverage, "elasticity": elasticity}
            lead.append(previous)
        return {"day": day, "heatmap": heatmap, "lead_time": lead}

    def status(self, day):
        result = []
        for source in SOURCES:
            amounts = dict(self.connection.execute(
                "SELECT status, count(*) FROM searches WHERE observed = ? AND source = ? GROUP BY status",
                (day.isoformat(), source),
            ))
            last_sample, collected = self.connection.execute(
                "SELECT observed, collected_at FROM searches WHERE source = ? AND status = 'available' "
                "ORDER BY observed DESC, collected_at DESC LIMIT 1", (source,),
            ).fetchone() or (None, None)
            result.append({"source": source, "available": amounts.get("available", 0),
                           "sold_out": amounts.get("sold_out", 0), "unavailable": amounts.get("unavailable", 0),
                           "failed": amounts.get("failed", 0),
                           "unattempted": len(ROUTES) * len(HORIZONS) - sum(amounts.values()),
                           "last_sample": last_sample, "last_sample_collected_at_utc": collected})
        return result
