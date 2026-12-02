from datetime import date, timedelta
from itertools import product

PAIRS = ("DEL-BOM", "DEL-BLR", "BOM-BLR", "DEL-CCU", "BLR-HYD", "MAA-DEL")
ROUTES = tuple(route for pair in PAIRS for route in (pair, "-".join(pair.split("-")[::-1])))
HEADLINE = (1, 7, 15, 30, 45)
HORIZONS = (1, 7, 15, 21, 30, 45)
SOURCES = {
    "airline": ("6E", "standard-economy"),
    "ota": ("AI", "standard-economy"),
}
CELLS = tuple(product(ROUTES, HORIZONS, SOURCES))
START = date(2026, 2, 1)
REFERENCE_END = START + timedelta(days=27)
DEMO_END = date(2027, 1, 31)  # one year of synthetic history
VERSION = "demo-1"
PROVENANCE = "Synthetic demo data"
COVERAGE = 0.8


def days(start, end):
    for offset in range((end - start).days + 1):
        yield start + timedelta(days=offset)
