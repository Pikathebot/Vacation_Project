"""Sample real FlightAPI quotes without writing to the synthetic index database."""

import argparse
import json
import os
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, InvalidOperation
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

ORIGIN = "https://api.flightapi.io"
HORIZONS = (7, 21, 30)
OUTPUT_DIR = Path(__file__).resolve().parent.parent / "data" / "flightapi_pilot"


def parse_quotes(payload, departure):
    legs = {leg["id"]: leg for leg in payload["legs"]}
    segments = {segment["id"]: segment for segment in payload.get("segments", [])}
    carriers = {carrier["id"]: carrier for carrier in payload.get("carriers", [])}
    quotes = []
    for itinerary in payload["itineraries"]:
        leg_ids = itinerary.get("leg_ids", [])
        if len(leg_ids) != 1:
            continue
        leg = legs.get(leg_ids[0], {})
        segment_ids = leg.get("segment_ids", [])
        departure_time = leg.get("departure") or ""
        if leg.get("stop_count") != 0 or len(segment_ids) != 1 or departure_time[:10] != departure:
            continue
        segment = segments.get(segment_ids[0], {})
        carrier_id = segment.get("marketing_carrier_id")
        carrier = carriers.get(carrier_id, {})
        for option in itinerary.get("pricing_options", []):
            price = option.get("price") or {}
            try:
                amount = Decimal(str(price.get("amount")))
            except InvalidOperation:
                continue
            if not amount.is_finite() or amount <= 0:
                continue
            currency = price.get("currency") or price.get("currency_code")
            if currency and currency != "INR":
                continue
            quotes.append({
                "itinerary": itinerary["id"],
                "departure_local": departure_time,
                "marketing_carrier_id": carrier_id,
                "marketing_carrier": carrier.get("iata") or carrier.get("display_code") or carrier.get("name"),
                "flight_number": segment.get("marketing_flight_number"),
                "agents": option.get("agent_ids", []),
                "fare_brands": (option.get("pricing_option_fare") or {}).get("brand_names", []),
                "fare_families": sorted({fare["fare_family"] for item in option.get("items", [])
                                         for fare in item.get("fares", []) if fare.get("fare_family")}),
                "displayed_price": str(amount),
                "reported_currency": currency,
                "quote_age": price.get("quote_age"),
                "price_last_updated": price.get("last_updated"),
                "mandatory_fees_verified": False,
            })
    return quotes


def provider_error(response, key):
    message = f"FlightAPI returned HTTP {response.status_code}"
    try:
        payload = response.json()
    except ValueError:
        return message
    if isinstance(payload, dict):
        for field in ("message", "detail", "error"):
            value = payload.get(field)
            if isinstance(value, str) and value.strip():
                value = re.sub(re.escape(key), "[redacted]", value, flags=re.IGNORECASE)
                value = re.sub(r"https?://\S+", "[URL removed]", value, flags=re.IGNORECASE)
                value = " ".join("".join(char if char.isprintable() else " " for char in value).split())
                return f"{message} — {value[:200]}"
    return message


def sample(client, key, now, horizons=HORIZONS):
    observation_day = now.astimezone(ZoneInfo("Asia/Kolkata")).date()
    for horizon in horizons:
        departure = (observation_day + timedelta(days=horizon)).isoformat()
        path = f"{ORIGIN}/onewaytrip/{key}/DEL/BOM/{departure}/1/0/0/Economy/INR"
        try:
            response = client.get(path, params={"region": "IN"})
        except httpx.RequestError:
            yield {"horizon": horizon, "error": "Network request failed"}
            return
        if not response.is_success:
            yield {"horizon": horizon, "error": provider_error(response, key)}
            return
        try:
            quotes = parse_quotes(response.json(), departure)
        except (ValueError, TypeError, AttributeError, KeyError):
            yield {"horizon": horizon, "error": "Unexpected FlightAPI response format"}
            return
        yield {"source": "FlightAPI.io", "observed_at_utc": datetime.now(timezone.utc).isoformat(),
               "route": "DEL-BOM", "departure_date": departure, "horizon": horizon,
               "requested_cabin": "Economy", "requested_currency": "INR", "quotes": quotes}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--horizon", type=int, choices=HORIZONS, help="Run only the selected booking window.")
    parser.add_argument("--save", action="store_true", help="Save quotes locally if your terms permit retention.")
    args = parser.parse_args()
    key = os.environ.get("FLIGHTAPI_KEY", "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_-]+", key):
        parser.exit(2, "Set FLIGHTAPI_KEY in your local environment.\n")
    now = datetime.now(timezone.utc)
    horizons = HORIZONS if args.horizon is None else (args.horizon,)
    with httpx.Client(timeout=30, follow_redirects=False) as client:
        results = list(sample(client, key, now, horizons))
    for result in results:
        horizon = result["horizon"]
        if "error" in result:
            print(f"T+{horizon} | {result['error']}")
            continue
        quotes = result["quotes"]
        print(f"T+{horizon} | {result['departure_date']} | {len(quotes)} nonstop offers")
        if quotes:
            lowest = min(Decimal(quote["displayed_price"]) for quote in quotes)
            print(f"  Lowest displayed price: {lowest:.2f} (INR requested; mandatory fees unverified)")
    if args.save and any(result.get("quotes") for result in results):
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
        target = OUTPUT_DIR / f"{now.strftime('%Y%m%dT%H%M%S%fZ')}.json"
        with target.open("x", encoding="utf-8") as output:
            json.dump(results, output, indent=2)
        print(f"Saved pilot responses to {target}")
    return int(len(results) != len(horizons) or any(not result.get("quotes") for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
