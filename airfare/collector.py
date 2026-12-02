import json
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from random import Random

from playwright.sync_api import Page

from .basket import CELLS, HORIZONS, ROUTES, SOURCES, START
from .scenarios import SCENARIOS

FIXTURES = Path(__file__).with_name("fixtures")
FIELDS = ("flight", "carrier", "product", "departure", "base", "tax", "udf", "fee", "total")
STATUSES = {"available", "sold_out", "unavailable", "failed"}


def money(paise):
    return f"₹{Decimal(paise) / 100:,.2f}"


# Synthetic travel-date demand: (start, end, % uplift, % uplift on Kolkata routes).
# Dates approximate the 2026 Indian festival calendar.
SEASONS = (
    (date(2026, 2, 27), date(2026, 3, 6), 12, 12),     # Holi
    (date(2026, 5, 15), date(2026, 6, 15), 25, 25),    # summer school holidays
    (date(2026, 7, 10), date(2026, 9, 15), -12, -12),  # monsoon lull
    (date(2026, 10, 15), date(2026, 10, 22), 15, 30),  # Durga Puja and Dussehra
    (date(2026, 10, 31), date(2026, 11, 12), 35, 35),  # Diwali
    (date(2026, 12, 20), date(2027, 1, 4), 30, 30),    # Christmas and New Year
)


def season_percent(departure, route):
    """Fare level for a travel date in percent: festival and holiday peaks, monsoon lull, Friday/Sunday premium."""
    percent = 100 + (6 if departure.weekday() in (4, 6) else 0)
    for start, end, uplift, kolkata in SEASONS:
        if start <= departure <= end:
            percent += kolkata if "CCU" in route else uplift
    return percent


def fixture_day(day, source):
    """Generate deterministic offers for the original local fixture pages."""
    carrier, fare_product = SOURCES[source]
    offset = (day - START).days
    controlled = offset < 28 or offset in SCENARIOS or offset in (34, 39, 41)
    for route_index, route in enumerate(ROUTES):
        for horizon in HORIZONS:
            rng = Random(f"{day}:{source}:{route}:{horizon}")
            state = rng.randrange(1000)
            status = "available"
            if offset == 40 and source == "ota":
                status = "failed"
            elif not controlled:
                if state < 18:
                    status = "sold_out"
                elif state < 28:
                    status = "unavailable"
                elif state < 36:
                    status = "failed"
            offers = []
            if status == "available":
                affected = route == "DEL-BOM" and horizon == 7
                first_slot = int(offset == 42 and affected)
                for slot in range(first_slot, 2):
                    demand = 0 if controlled else 32_000 + 150 * (offset - 28) + rng.randrange(-22_000, 22_001)
                    base = (255_000 + route_index * 17_000 + 190_000 // (horizon + 1)
                            + slot * 21_000 + demand)
                    if controlled:
                        base = base // 100 * 100  # each component can be scaled by 1/5 in whole paise
                    else:
                        base = base * season_percent(day + timedelta(days=horizon), route) // 100
                    tax, udf, fee = base * 5 // 100, 14_000, (24_900 if source == "ota" else 0)
                    numerator = 6 if offset == 29 else 20 if offset == 35 and affected else 5
                    base, tax, udf, fee = (part * numerator // 5 for part in (base, tax, udf, fee))
                    offers.append({
                        "flight": f"{carrier}{200 + route_index * 2 + slot}",
                        "carrier": carrier, "product": fare_product,
                        "departure": (day + timedelta(days=horizon)).isoformat(),
                        "base": money(base), "tax": money(tax), "udf": money(udf),
                        "fee": money(fee), "total": money(base + tax + udf + fee),
                    })
                if offset == 34:
                    offers.append(offers[0])
            yield {"route": route, "horizon": horizon, "status": status, "offers": offers}


@dataclass(frozen=True)
class HtmlCollector:
    source: str
    selector: str
    extract: str

    def collect(self, page: Page, day: date):
        template = (FIXTURES / f"{self.source}.html").read_text(encoding="utf-8")
        data = json.dumps(list(fixture_day(day, self.source))).replace("<", r"\u003c")
        page.set_content(template.replace("__FIXTURE_DATA__", data), wait_until="load")
        return page.locator(self.selector).evaluate_all(self.extract, FIELDS)


COLLECTORS = (
    HtmlCollector("airline", "#results tr", """(rows, fields) => rows.map(row => ({
        route: row.dataset.route, horizon: Number(row.dataset.days),
        status: row.querySelector('[data-field="status"]').textContent,
        offers: [...row.querySelectorAll('[data-field="offers"] span')].map(quote =>
            Object.fromEntries(fields.map(field => [
                field, field === 'total' ? quote.textContent : quote.dataset[field] ?? null
            ])))
    }))"""),
    HtmlCollector("ota", "main article", """(cards, fields) => cards.map(card => ({
        route: card.dataset.fromTo, horizon: Number(card.dataset.departureOffset),
        status: card.getAttribute('aria-label'),
        offers: [...card.querySelectorAll('.itinerary')].map(quote =>
            Object.fromEntries(fields.map(field => [
                field, quote.querySelector('.' + field)?.textContent ?? null
            ])))
    }))"""),
)


def parse_money(value):
    if value is None:
        return None
    try:
        amount = Decimal(value.removeprefix("₹").replace(",", "")) * 100
        if amount.is_finite() and 0 <= amount <= 1_000_000_000 and amount == amount.to_integral_value():
            return int(amount)
    except (AttributeError, InvalidOperation):
        pass
    raise ValueError("Invalid INR amount")


def normalize(day, source, route, horizon, offer):
    carrier, product = SOURCES[source]
    if (route, horizon, source) not in CELLS:
        raise ValueError("Unknown basket cell")
    departure = (day + timedelta(days=horizon)).isoformat()
    if (offer.get("carrier"), offer.get("product"), offer.get("departure")) != (carrier, product, departure):
        raise ValueError("Offer does not match the fixed basket")
    flight = offer.get("flight")
    if not isinstance(flight, str) or not flight.strip():
        raise ValueError("Missing flight identity")
    components = [parse_money(offer.get(field)) for field in ("base", "tax", "udf", "fee")]
    total = parse_money(offer.get("total"))
    known = sum(value for value in components if value is not None)
    if not total or known > total or (None not in components and known != total):
        raise ValueError("Total and mandatory charges do not reconcile")
    return flight, carrier, product, departure, *components, total


def prepare_search(day, source, search):
    route, horizon, status = search["route"], search["horizon"], search["status"]
    if status not in STATUSES:
        status = "failed"
    quotes = {}
    if status == "available":
        for offer in search["offers"]:
            try:
                quote = normalize(day, source, route, horizon, offer)
            except ValueError:
                continue
            # If an itinerary is shown twice, retain the lowest valid total.
            previous = quotes.get(quote[0])
            if previous is None or quote[-1] < previous[-1]:
                quotes[quote[0]] = quote
        if not quotes:
            status = "failed"
    return status, list(quotes.values())
