from datetime import timedelta

from .basket import START

FIXTURE_VERSION = 3
SCENARIOS = {
    28: ("Flat market", "All offers return at their reference-period prices.", 100, 1),
    29: ("Basket rises 20%", "Every payable fare increases by exactly 20%.", 120, 1),
    35: ("Festival spike", "DEL–BOM T+7 fares quadruple. Other cells stay flat.", 105, 1),
    40: ("Aggregator outage", "One of two sources fails across all routes.", None, 0.5),
    42: ("Cheaper fare disappears", "The cheapest offer at DEL–BOM T+7 drops out; matched fares stay flat.", None, 1),
}


def presets():
    return [
        {"day": START + timedelta(days=offset), "label": label, "description": description,
         "expected_index": index, "expected_coverage": coverage}
        for offset, (label, description, index, coverage) in SCENARIOS.items()
    ]
