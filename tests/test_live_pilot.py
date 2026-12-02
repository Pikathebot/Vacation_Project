from datetime import datetime, timezone

import httpx

from airfare.live_pilot import sample


def test_pilot_uses_ist_dates_and_filters_quotes():
    calls = []

    def provider(request):
        path = request.url.path.split("/")
        assert path[1:5] == ["onewaytrip", "test_key", "DEL", "BOM"]
        assert path[6:] == ["1", "0", "0", "Economy", "INR"]
        assert request.url.params["region"] == "IN"
        departure = path[5]
        calls.append(departure)
        return httpx.Response(200, json={
            "legs": [
                {"id": "direct", "stop_count": 0, "segment_ids": ["flight"], "departure": departure + "T14:00:00"},
                {"id": "connection", "stop_count": 1, "segment_ids": ["a", "b"], "departure": departure + "T10:00:00"},
            ],
            "segments": [{"id": "flight", "marketing_carrier_id": 1, "marketing_flight_number": "123"}],
            "carriers": [{"id": 1, "iata": "6E"}],
            "itineraries": [
                {"id": "direct", "leg_ids": ["direct"], "pricing_options": [
                    {"price": {"amount": 4380.25}},
                    {"price": {"amount": 50, "currency": "USD"}},
                ]},
                {"id": "connection", "leg_ids": ["connection"], "pricing_options": [
                    {"price": {"amount": 3000}},
                ]},
            ],
        })

    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        results = list(sample(client, "test_key", datetime(2026, 11, 27, 20, tzinfo=timezone.utc)))
    assert calls == ["2026-12-05", "2026-12-19", "2026-12-28"]
    for result in results:
        quote, = result["quotes"]
        assert quote["displayed_price"] == "4380.25"
        assert quote["marketing_carrier"] == "6E"
        assert quote["mandatory_fees_verified"] is False


def test_pilot_stops_after_api_error_without_exposing_key():
    def provider(request):
        return httpx.Response(401, text=str(request.url))

    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        results = list(sample(client, "test_key", datetime(2026, 11, 27, tzinfo=timezone.utc)))
    assert results == [{"horizon": 7, "error": "FlightAPI returned HTTP 401"}]


def test_single_horizon_reports_provider_message_with_key_redacted():
    def provider(request):
        assert "/2026-12-27/" in request.url.path
        return httpx.Response(400, json={"message": f"Date rejected for TEST_KEY at {request.url}"})

    with httpx.Client(transport=httpx.MockTransport(provider)) as client:
        results = list(sample(client, "test_key", datetime(2026, 11, 27, tzinfo=timezone.utc), (30,)))
    assert results == [{"horizon": 30, "error":
                        "FlightAPI returned HTTP 400 — Date rejected for [redacted] at [URL removed]"}]
