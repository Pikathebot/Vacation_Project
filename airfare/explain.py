from datetime import timedelta
from statistics import geometric_mean, mean, median

from .basket import COVERAGE, HEADLINE, ROUTES, SOURCES
from .index import is_flagged, summarize


def source_detail(index, observed, previous, cell, statuses):
    route, horizon, source, carrier, product = cell
    quotes = index.flights.get((observed, cell), {})
    prior = index.flights.get((previous, cell), {})
    matched = quotes.keys() & prior.keys()
    relative, flagged = index.matched_cell(observed, cell)
    baseline = index.baselines.get(cell)
    return {
        "source": source,
        "carrier": carrier,
        "fare_product": product,
        "status": statuses.get((route, horizon, source), "unattempted"),
        "quote_count": len(quotes),
        "reference_median_paise": baseline,
        "observed_median_paise": median(quote["total"] for quote in quotes.values()) if quotes else None,
        "relative": relative,
        "flagged_quotes": flagged,
        "matched_flights": len(matched),
        "jevons_link": 100 * geometric_mean(quotes[flight]["total"] / prior[flight]["total"]
                                           for flight in sorted(matched)) if matched else None,
        "quotes": [
            {**{field: quote[field] for field in ("flight", "departure", "base", "tax", "udf", "fee", "total")},
             "flagged": is_flagged(quote["total"], baseline)}
            for quote in sorted(quotes.values(), key=lambda quote: quote["flight"])
        ],
    }


def explain_day(index, day):
    observed = day.isoformat()
    previous = (day - timedelta(days=1)).isoformat()
    statuses = {(row["route"], row["horizon"], row["source"]): row["status"]
                for row in index.connection.execute("SELECT * FROM searches WHERE observed = ?", (observed,))}
    groups, comparison = [], []
    expected = len(ROUTES) * len(HEADLINE) * len(SOURCES)
    matched_cells = 0
    for route in ROUTES:
        for horizon in HEADLINE:
            cells = [(route, horizon, source, carrier, product)
                     for source, (carrier, product) in SOURCES.items()]
            sources = [source_detail(index, observed, previous, cell, statuses) for cell in cells]
            links = [row["jevons_link"] for row in sources if row["jevons_link"] is not None]
            relatives = [row["relative"] for row in sources if row["relative"] is not None]
            prior = [index.matched_cell(previous, cell)[0] for cell in cells]
            prior = [value for value in prior if value is not None]
            if links:
                matched_cells += len(links)
                comparison.append(mean(links))
            groups.append({
                "route": route, "horizon": horizon, "sources": sources,
                "relative": mean(relatives) if relatives else None,
                "prior_relative": mean(prior) if prior else None,
                "missing_cells": len(SOURCES) - len(relatives),
                "flagged_quotes": sum(row["flagged_quotes"] for row in sources),
            })

    coverage, headline, flagged = index.daily(day, ROUTES, HEADLINE)
    _, prior_headline, _ = index.daily(day - timedelta(days=1), ROUTES, HEADLINE)
    matched_coverage = matched_cells / expected
    short_jevons_link = summarize(matched_coverage, comparison)
    current_groups = sum(group["relative"] is not None for group in groups)
    prior_groups = sum(group["prior_relative"] is not None for group in groups)
    for group in groups:
        contribution = None
        if headline is not None:
            contribution = ((group["relative"] or 100) - 100) / current_groups
            if prior_headline is not None:
                contribution -= ((group["prior_relative"] or 100) - 100) / prior_groups
        group["contribution_points"] = round(contribution, 6) if contribution is not None else None
        del group["prior_relative"]
    groups.sort(key=lambda group: (-abs(group["contribution_points"] or 0),
                                   -group["missing_cells"], -group["flagged_quotes"]))
    return {
        "day": day, "headline_index": headline, "coverage": coverage,
        "prior_day": previous, "prior_headline_index": prior_headline,
        "contribution_basis": "previous_day" if prior_headline is not None else "reference",
        "matched_coverage": matched_coverage, "short_jevons_link": short_jevons_link,
        "missing_cells": sum(group["missing_cells"] for group in groups), "expected_cells": expected,
        "flagged_quotes": flagged, "groups": groups,
        "scenario": next((item for item in index.scenarios if item["day"] == day), None),
    }
