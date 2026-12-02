import json
import os
import sqlite3
from contextlib import closing
from pathlib import Path

from .basket import CELLS, SOURCES
from .collector import prepare_search

DEFAULT_DB = Path(__file__).resolve().parent.parent / "data" / "demo.sqlite3"
SCHEMA = """
CREATE TABLE IF NOT EXISTS searches (
    observed TEXT, route TEXT, horizon INTEGER, source TEXT,
    status TEXT NOT NULL, collected_at TEXT NOT NULL, raw_json TEXT,
    PRIMARY KEY (observed, route, horizon, source)
);
CREATE TABLE IF NOT EXISTS quotes (
    observed TEXT, route TEXT, horizon INTEGER, source TEXT, flight TEXT,
    carrier TEXT NOT NULL, product TEXT NOT NULL, departure TEXT NOT NULL,
    base INTEGER, tax INTEGER, udf INTEGER, fee INTEGER, total INTEGER NOT NULL,
    PRIMARY KEY (observed, route, horizon, source, flight),
    FOREIGN KEY (observed, route, horizon, source)
        REFERENCES searches (observed, route, horizon, source)
);
"""


def database_path():
    return Path(os.environ.get("APX_DB", DEFAULT_DB))


def connect(path, read_only=False):
    target = path.resolve()
    if read_only:
        connection = sqlite3.connect(f"{target.as_uri()}?mode=ro", uri=True)
    else:
        target.parent.mkdir(parents=True, exist_ok=True)
        connection = sqlite3.connect(target)
        connection.execute("PRAGMA foreign_keys=ON")
        connection.executescript(SCHEMA)
    connection.row_factory = sqlite3.Row
    return connection


def save_source(path, day, source, collected_at, results, replace_fixture_failures=False):
    by_cell = {(row["route"], row["horizon"]): row for row in results}
    expected = {(route, horizon) for route, horizon, provider in CELLS if provider == source}
    if source not in SOURCES or len(by_cell) != len(results) or by_cell.keys() - expected:
        raise ValueError("Unexpected or duplicate search cells")
    with closing(connect(path)) as connection, connection:
        connection.execute("BEGIN IMMEDIATE")
        for route, horizon in sorted(expected):
            raw = by_cell.get((route, horizon))
            status, quotes = prepare_search(day, source, raw) if raw else ("failed", [])
            key = (day.isoformat(), route, horizon, source)
            explicit_failure = raw is not None and raw["status"] == "failed"
            if status == "failed" and not (replace_fixture_failures and explicit_failure) and connection.execute(
                "SELECT 1 FROM searches WHERE (observed, route, horizon, source) = (?, ?, ?, ?) AND status != 'failed'",
                key,
            ).fetchone():
                continue
            connection.execute(
                """INSERT INTO searches VALUES (?, ?, ?, ?, ?, ?, ?)
                   ON CONFLICT (observed, route, horizon, source) DO UPDATE SET
                   status = excluded.status, collected_at = excluded.collected_at, raw_json = excluded.raw_json""",
                (*key, status, collected_at, json.dumps(raw, ensure_ascii=False) if raw else None),
            )
            connection.execute(
                "DELETE FROM quotes WHERE (observed, route, horizon, source) = (?, ?, ?, ?)", key
            )
            connection.executemany(
                "INSERT INTO quotes VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [(*key, *quote) for quote in quotes],
            )
