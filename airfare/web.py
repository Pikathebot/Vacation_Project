import csv
import io
from copy import copy
from contextlib import closing
from datetime import date
from functools import lru_cache
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from plotly.offline import get_plotlyjs
from typing_extensions import TypedDict

from .basket import COVERAGE, HEADLINE, HORIZONS, PROVENANCE, REFERENCE_END, ROUTES, SOURCES, START, VERSION
from .index import FareIndex, bucket
from .explain import explain_day
from .scenarios import FIXTURE_VERSION, presets
from .store import connect, database_path

STATIC = Path(__file__).with_name("static")
Frequency = Literal["daily", "weekly", "monthly"]
View = Literal["headline", "cpi21"]
METADATA = {
    "provenance": PROVENANCE,
    "basket_version": VERSION,
    "reference_start": START.isoformat(),
    "reference_end": REFERENCE_END.isoformat(),
    "minimum_coverage": COVERAGE,
    "dgca_backtest": "pending",
}


class SeriesPoint(TypedDict):
    start: date
    end: date
    index: float | None
    cell_coverage: float
    day_coverage: float
    publishable_days: int
    expected_days: int
    flagged_quotes: int


class IndexSeries(TypedDict):
    provenance: str
    basket_version: str
    reference_start: date
    reference_end: date
    minimum_coverage: float
    dgca_backtest: str
    frequency: Frequency
    view: View
    route: str
    last_sample_day: date
    points: list[SeriesPoint]


@lru_cache(maxsize=1)
def plotly_bundle():
    return get_plotlyjs()


def create_app(path=None):
    app = FastAPI(title="India Airfare Price Index", version="1.0", docs_url=None, redoc_url=None,
                  description="Experimental Airfare Price Index. Synthetic demo data.")
    db = database_path() if path is None else path
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    def open_store():
        if not db.is_file():
            raise HTTPException(503, "Seed demo data with python -m airfare.cli --seed")
        return closing(connect(db, read_only=True))

    loaded = {}

    def load_index(connection):
        """Reuse loaded quotes until the database file changes. Each request gets its own copy and connection."""
        stat = db.stat()
        stamp = stat.st_mtime_ns, stat.st_size
        cached = loaded.get(stamp)
        if cached is None:
            cached = FareIndex(connection)
            loaded.clear()
            loaded[stamp] = cached
            return cached
        index = copy(cached)
        index.connection = connection
        connection.execute("BEGIN")
        return index

    @app.get("/", include_in_schema=False)
    def dashboard():
        return FileResponse(STATIC / "index.html")

    @app.get("/docs", include_in_schema=False)
    def docs():
        return FileResponse(STATIC / "docs.html")

    @app.get("/plotly.js", include_in_schema=False)
    def plotly_js():
        return Response(plotly_bundle(), media_type="text/javascript",
                        headers={"Cache-Control": "public, max-age=3600"})

    @app.get("/api/v1/basket")
    def basket():
        return {**METADATA, "routes": ROUTES, "horizons": HORIZONS,
                "headline_horizons": HEADLINE, "route_weight": 1 / len(ROUTES),
                "headline_horizon_weight": 1 / len(HEADLINE),
                "sources": [{"id": source, "carrier": carrier, "fare_product": product,
                             "weight": 1 / len(SOURCES)} for source, (carrier, product) in SOURCES.items()]}

    @app.get("/api/v1/scenarios")
    def scenarios():
        with open_store() as connection:
            ready = connection.execute("PRAGMA user_version").fetchone()[0] == FIXTURE_VERSION
            return {**METADATA, "scenarios": presets() if ready else []}

    def get_series(frequency, view, route, start, end):
        if route is not None and route not in ROUTES:
            raise HTTPException(422, "Unknown route")
        with open_store() as connection:
            index = load_index(connection)
            first = max(START, start or START)
            last = date.fromisoformat(index.last) if index.last else START
            if end is not None and start is not None and start > end:
                raise HTTPException(422, "Start date must precede end date")
            final = min(end, last) if end is not None else last
            points = []
            if index.last and first <= final:
                first = max(START, bucket(first, frequency)[0])
                final = min(last, bucket(final, frequency)[1])
                points = index.series(first, final, frequency, (route,) if route else ROUTES, view)
        return {**METADATA, "frequency": frequency, "view": view,
                "route": route or "all", "last_sample_day": last, "points": points}

    @app.get("/api/v1/index", response_model=IndexSeries)
    def series(frequency: Frequency = "daily", view: View = "headline", route: str | None = None,
               start: date | None = None, end: date | None = None):
        return get_series(frequency, view, route, start, end)

    @app.get("/api/v1/index.csv", response_class=Response,
             responses={200: {"content": {"text/csv": {"schema": {"type": "string"}}}}})
    def export(frequency: Frequency = "daily", view: View = "headline", route: str | None = None,
               start: date | None = None, end: date | None = None):
        data = get_series(frequency, view, route, start, end)
        metadata = {key: value for key, value in data.items() if key != "points"}
        fields = ("start", "end", "index", "cell_coverage", "day_coverage",
                  "publishable_days", "expected_days", "flagged_quotes")
        output = io.StringIO()
        writer = csv.DictWriter(output, [*metadata, *fields])
        writer.writeheader()
        writer.writerows({**metadata, **point} for point in data["points"])
        return Response(output.getvalue(), media_type="text/csv",
                        headers={"Content-Disposition": 'attachment; filename="apix-synthetic.csv"'})

    @app.get("/api/v1/snapshot")
    def snapshot(day: date):
        with open_store() as connection:
            return {**METADATA, **load_index(connection).snapshot(day)}

    @app.get("/api/v1/collection-status")
    def collection_status(day: date):
        with open_store() as connection:
            return {**METADATA, "day": day, "sources": load_index(connection).status(day)}

    @app.get("/api/v1/explain")
    def explain(day: date):
        if day < START:
            raise HTTPException(422, "Date precedes the prototype reference period")
        with open_store() as connection:
            return {**METADATA, **explain_day(load_index(connection), day)}

    return app


app = create_app()
