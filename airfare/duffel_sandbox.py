"""Optional quote API demonstration. Test offers are never written to the index database."""

import os
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import httpx

ENDPOINT = "https://api.duffel.com/air/offer_requests"


def count_test_offers(client, token, departure):
    if not token.startswith("duffel_test_") or token == "duffel_test_":
        raise ValueError("Set DUFFEL_TEST_TOKEN to a Duffel test-mode token.")
    response = client.post(
        ENDPOINT,
        headers={"Authorization": f"Bearer {token}", "Duffel-Version": "v2", "Accept": "application/json"},
        json={"data": {"slices": [{"origin": "DEL", "destination": "BOM", "departure_date": departure}],
                       "passengers": [{"type": "adult"}], "cabin_class": "economy", "max_connections": 0}},
    )
    response.raise_for_status()
    data = response.json()["data"]
    if data["live_mode"] is not False:
        raise ValueError("Expected a test-mode response.")
    return len(data["offers"])


def main():
    token = os.environ.get("DUFFEL_TEST_TOKEN", "")
    departure = (datetime.now(ZoneInfo("Asia/Kolkata")).date() + timedelta(days=21)).isoformat()
    try:
        with httpx.Client(timeout=35) as client:
            count = count_test_offers(client, token, departure)
    except (ValueError, KeyError, TypeError, httpx.HTTPError):
        print("Duffel sandbox check failed. Verify the test token and internet access.")
        return 1
    print(f"Duffel sandbox | DEL-BOM | {departure} | {count} test offers")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
