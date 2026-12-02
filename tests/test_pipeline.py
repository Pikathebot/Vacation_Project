import csv
import io
import json
from contextlib import closing
from datetime import date, timedelta
from math import log
from statistics import mean

import httpx
import pytest
from fastapi.testclient import TestClient

from airfare.backtest import backtest, is_synthetic
from airfare.basket import HEADLINE, PROVENANCE, REFERENCE_END, ROUTES, SOURCES, START
from airfare.cli import collect, seed
from airfare.collector import money, normalize, prepare_search
from airfare.duffel_sandbox import ENDPOINT, count_test_offers
from airfare.index import FareIndex
from airfare.store import connect, save_source
from airfare.web import create_app


def test_duffel_sandbox_rejects_live_tokens_and_uses_test_offers():
    def sandbox(request):
        assert str(request.url) == ENDPOINT
        assert request.headers["Authorization"] == "Bearer duffel_test_example"
        assert json.loads(request.content)["data"]["max_connections"] == 0
        return httpx.Response(201, json={"data": {"live_mode": False, "offers": [{}, {}]}})

    with httpx.Client(transport=httpx.MockTransport(sandbox)) as client:
        with pytest.raises(ValueError, match="test-mode token"):
            count_test_offers(client, "duffel_live_example", "2026-12-18")
        assert count_test_offers(client, "duffel_test_example", "2026-12-18") == 2


def make_offer(day, source, total):
    carrier, product = SOURCES[source]
    return {"flight": f"{carrier}201", "carrier": carrier, "product": product,
            "departure": (day + timedelta(days=1)).isoformat(), "base": money(total - 2700),
            "tax": money(1000), "udf": money(500), "fee": money(1200), "total": money(total)}


def result(day, source, route, total, status="available"):
    return {"route": route, "horizon": 1, "status": status,
            "offers": [make_offer(day, source, total)] if status == "available" else []}


def test_mandatory_fees_and_duplicates():
    test = result(START, "ota", ROUTES[0], 10000)
    test["offers"].extend([make_offer(START, "ota", 11000), test["offers"][0]])
    status, quotes = prepare_search(START, "ota", test)
    assert status == "available"
    assert len(quotes) == 1
    assert quotes[0][-5:] == (7300, 1000, 500, 1200, 10000)
    with pytest.raises(ValueError, match="do not reconcile"):
        normalize(START, "ota", ROUTES[0], 1, {**test["offers"][0], "fee": "₹0"})
    undisclosed = {**test["offers"][0], "fee": None}
    assert normalize(START, "ota", ROUTES[0], 1, undisclosed)[-2:] == (None, 10000)


def test_fixed_weights_and_suppression(tmp_path):
    path = tmp_path / "manual.sqlite3"
    day = REFERENCE_END + timedelta(days=1)
    timestamp = "2026-01-01T00:00:00+00:00"
    routes = ROUTES[:3]
    for source in SOURCES:
        save_source(path, START, source, timestamp, [
            result(START, source, route, 10000) for route in routes
        ])
    save_source(path, day, "airline", timestamp, [
        result(day, "airline", route, 12000) for route in routes
    ])
    save_source(path, day, "ota", timestamp, [
        result(day, "ota", routes[0], 30000),
        result(day, "ota", routes[1], 10000),
        result(day, "ota", routes[2], 10000, "sold_out"),
    ])
    # A transient retry does not discard the last valid source observations.
    save_source(path, day, "airline", timestamp, [])
    with closing(connect(path, read_only=True)) as db:
        index = FareIndex(db)
        coverage, value, flagged = index.daily(day, routes, (1,))
        assert coverage == pytest.approx(5 / 6)
        assert value == pytest.approx((210 + 110 + 120) / 3, abs=0.0001)
        assert flagged == 1
        assert index.daily(day, ROUTES[:4], (1,))[1] is None
        states = {item["source"]: item for item in index.status(day)}
        assert states["ota"]["sold_out"] == 1
        assert states["airline"]["available"] == 3
        assert states["airline"]["failed"] > 0
        assert all(item["unattempted"] == 72 for item in index.status(day + timedelta(days=1)))


def test_api_reloads_index_after_new_collection(tmp_path):
    path = tmp_path / "cache.sqlite3"
    day = START + timedelta(days=1)
    save_source(path, START, "airline", "2026-01-01T00:00:00+00:00", [result(START, "airline", ROUTES[0], 10000)])
    with TestClient(create_app(path)) as client:
        assert client.get("/api/v1/index").json()["last_sample_day"] == START.isoformat()
        assert client.get("/api/v1/index").json()["last_sample_day"] == START.isoformat()  # served from cache
        save_source(path, day, "airline", "2026-01-02T00:00:00+00:00", [result(day, "airline", ROUTES[0], 12000)])
        assert client.get("/api/v1/index").json()["last_sample_day"] == day.isoformat()
        status = client.get(f"/api/v1/collection-status?day={day}").json()["sources"]
        assert status[0]["available"] == 1


def test_dgca_backtest_hand_calculation(tmp_path):
    path = tmp_path / "backtest.sqlite3"
    for day, total in ((date(2026, 3, 2), 10000), (date(2026, 3, 9), 12000)):
        save_source(path, day, "airline", "2026-01-01T00:00:00+00:00", [result(day, "airline", "DEL-BOM", total)])
    with closing(connect(path, read_only=True)) as db:
        report = backtest(db, {("DEL-BOM", "2026-03"): 100.0, ("BOM-DEL", "2026-03"): 90.0})
        assert is_synthetic(db)
    assert report["rows"] == [{"route": "DEL-BOM", "month": "2026-03", "observation_days": 2,
                               "apix_median_inr": 110.0, "dgca_average_inr": 100.0,
                               "difference_inr": 10.0, "difference_pct": 10.0}]
    assert report["matched_route_months"] == 1 and report["benchmark_route_months"] == 2
    assert not report["meets_minimum_days"]


@pytest.fixture(scope="module")
def seeded(tmp_path_factory):
    path = tmp_path_factory.mktemp("fixtures") / "demo.sqlite3"
    # An existing database can already contain an available quote on the new outage date.
    day = START + timedelta(days=40)
    save_source(path, day, "ota", "2026-01-01T00:00:00+00:00", [result(day, "ota", ROUTES[0], 10000)])
    assert seed(path, if_needed=True) == 0
    return path


def test_real_browser_pipeline_and_idempotency(seeded):
    duplicate_day = START + timedelta(days=34)
    with closing(connect(seeded, read_only=True)) as db:
        assert db.execute("SELECT COUNT(*) FROM searches").fetchone()[0] == 365 * 144
        assert {row[0] for row in db.execute("SELECT DISTINCT status FROM searches")} == {
            "available", "sold_out", "unavailable", "failed",
        }
        raw = db.execute("SELECT raw_json FROM searches WHERE observed=? AND status='available' LIMIT 1",
                         (duplicate_day.isoformat(),)).fetchone()[0]
        assert raw.count('"flight"') == 3
        quotes = [tuple(row) for row in db.execute("SELECT * FROM quotes ORDER BY observed, route, horizon, source, flight")]
    assert collect(seeded, duplicate_day, duplicate_day) == 0
    with closing(connect(seeded, read_only=True)) as db:
        retried = [tuple(row) for row in db.execute("SELECT * FROM quotes ORDER BY observed, route, horizon, source, flight")]
        assert quotes == retried


def test_api_csv_and_calendar_periods(seeded):
    with TestClient(create_app(seeded)) as client:
        daily = client.get("/api/v1/index").json()["points"]
        march = client.get("/api/v1/index?frequency=monthly").json()["points"][1]
        march_days = [row["index"] for row in daily if row["start"].startswith("2026-03") and row["index"] is not None]
        assert march["index"] == round(mean(march_days), 4)
        selected = client.get("/api/v1/index?frequency=monthly&start=2026-03-05&end=2026-03-10")
        assert selected.json()["points"] == [march]
        assert len(daily) == 365
        assert march["expected_days"] == 31
        assert any(row["index"] is None and row["cell_coverage"] < 0.8 for row in daily)
        assert any(row["flagged_quotes"] >= 1 and row["index"] is not None for row in daily)
        monthly = {row["start"][:7]: row for row in client.get("/api/v1/index?frequency=monthly").json()["points"]}
        assert len(monthly) == 12 and monthly["2027-01"]["expected_days"] == 31
        assert monthly["2026-11"]["index"] > monthly["2026-04"]["index"] > monthly["2026-08"]["index"]  # Diwali > normal > monsoon
        weekly = client.get("/api/v1/index?frequency=weekly").json()["points"]
        assert weekly[0]["index"] is None and weekly[0]["expected_days"] == 7
        query = "?frequency=weekly&view=cpi21&route=DEL-BOM"
        series = client.get("/api/v1/index" + query).json()
        export = list(csv.DictReader(io.StringIO(client.get("/api/v1/index.csv" + query).text)))
        assert [row["index"] for row in export] == [
            "" if row["index"] is None else str(row["index"]) for row in series["points"]
        ]
        assert {row["provenance"] for row in export} == {PROVENANCE}
        assert client.get("/api/v1/index?route=AAA-BBB").status_code == 422
        assert client.get("/api/v1/basket").json()["headline_horizons"] == list(HEADLINE)
        lead = client.get("/api/v1/snapshot?day=2026-04-04").json()["lead_time"]
        assert lead[3]["horizon"] == 21 and lead[0]["elasticity"] is None
        for shorter, longer in zip(lead, lead[1:]):
            expected = log(longer["fare_inr"] / shorter["fare_inr"]) / log(longer["horizon"] / shorter["horizon"])
            assert longer["elasticity"] == pytest.approx(expected, abs=1e-4)
        assert "/api/v1/collection-status" in client.get("/openapi.json").json()["paths"]


def test_scenario_truth_and_attribution(seeded):
    with TestClient(create_app(seeded)) as client:
        scenarios = client.get("/api/v1/scenarios").json()["scenarios"]
        details = {item["label"]: client.get("/api/v1/explain", params={"day": item["day"]}).json()
                   for item in scenarios}
        flat = details["Flat market"]
        assert (flat["headline_index"], flat["short_jevons_link"], flat["coverage"]) == (100, 100, 1)
        rise = details["Basket rises 20%"]
        assert (rise["headline_index"], rise["short_jevons_link"], rise["coverage"]) == (120, 120, 1)
        assert sum(group["contribution_points"] for group in rise["groups"]) == pytest.approx(20, abs=0.0001)
        festival = details["Festival spike"]
        assert (festival["headline_index"], festival["short_jevons_link"], festival["coverage"]) == (105, 105, 1)
        top = festival["groups"][0]
        assert (top["route"], top["horizon"], top["contribution_points"], top["flagged_quotes"]) == (
            "DEL-BOM", 7, 5, 4
        )
        assert all(quote["flagged"] and quote["total"] == sum(quote[field] for field in ("base", "tax", "udf", "fee"))
                   for source in top["sources"] for quote in source["quotes"])
        outage = details["Aggregator outage"]
        assert outage["headline_index"] is None and outage["short_jevons_link"] is None
        assert outage["coverage"] == outage["matched_coverage"] == 0.5
        assert outage["missing_cells"] == 60
        assert all(group["contribution_points"] is None and group["sources"][1]["status"] == "failed"
                   for group in outage["groups"])
        mix = details["Cheaper fare disappears"]
        assert mix["headline_index"] > 100 and mix["short_jevons_link"] == 100
        assert mix["coverage"] == mix["matched_coverage"] == 1
        assert all(source["matched_flights"] == 1 for source in mix["groups"][0]["sources"])
