"""Build the editable 10-slide deck from a running seeded demo, verifying dashboard, API and CSV agreement."""

import argparse
import csv
import io
import os
from pathlib import Path

from PIL import Image
from playwright.sync_api import expect, sync_playwright
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.util import Inches, Pt

HERE = Path(__file__).resolve().parent
# Same palette as airfare/static/dashboard.css.
PAPER, SURFACE, SUNKEN, INK, MUTED, LINE = "#F6F3EC", "#FFFDF8", "#EFEBE1", "#1B1F1D", "#5B625D", "#E3DDD0"
ACCENT, ACCENT_SOFT, OCHRE, WARN_BG, WARN_INK = "#1F5F56", "#E2EBE5", "#A2612A", "#F4E5C2", "#6B4710"
SERIF, SANS = "Georgia", "Segoe UI"
CPI = "https://www.pib.gov.in/PressReleaseIframePage.aspx?PRID=2227012&lang=2&reg=48"
MO = "https://mospi.gov.in/uploads/documents/documents/1770882257889-Expert_Group_Report_CPI.pdf"
SIH = "https://sih2026.vuce.in/ps/SIH26056"
DGCA = "https://www.pib.gov.in/PressReleasePage.aspx?PRID=1810467&lang=2&reg=48"
SCENARIOS = [("Flat market", "100"), ("Basket rises 20%", "120"), ("Festival spike", "105"),
             ("Aggregator outage", "Suppressed"), ("Cheaper fare disappears", None)]


def capture(url):
    """Capture dashboard screenshots and verify scenario truths and API/CSV agreement."""
    browsers = HERE.parent / ".venv" / "browsers"  # same lookup as airfare/__init__.py
    if browsers.is_dir():
        os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", str(browsers))
    shots, results = {}, []
    with sync_playwright() as playwright:
        channel = os.environ.get("APX_BROWSER_CHANNEL")
        browser = playwright.chromium.launch(channel=channel) if channel else playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1440, "height": 1000}, device_scale_factor=2)
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        origin = url.rstrip("/")
        page.route("**/*", lambda route: route.continue_() if route.request.url.startswith(origin + "/") else route.abort())
        page.goto(origin + "/")
        expect(page.locator("html")).to_have_attribute("data-ready", "true", timeout=20_000)
        page.wait_for_timeout(400)
        headline = {"index": page.locator("#latest").inner_text(), "day": page.locator("#latest-day").inner_text(),
                    "summary": page.locator("#latest-summary").inner_text()}
        shots["trend"] = page.locator("#trend-section").screenshot()
        shots["analysis"] = page.locator(".chart-grid").screenshot()
        for scenario, expected in SCENARIOS:
            page.get_by_role("button", name=scenario, exact=True).click()
            expect(page.locator("#scenario-note")).to_contain_text(scenario)
            if expected is None:
                expect(page.locator("#scenario-jevons")).to_have_text("0%")
            else:
                expect(page.locator("#scenario-index")).to_have_text(expected)
            if scenario == "Aggregator outage":
                expect(page.locator("#scenario-coverage")).to_have_text("50%")
            results.append((scenario, expected or "Jevons 0%", page.locator("#scenario-index").inner_text(),
                            page.locator("#scenario-jevons").inner_text(), page.locator("#scenario-coverage").inner_text()))
            if scenario == "Festival spike":
                expect(page.locator("#fare-rows")).to_contain_text("6E200")
        with page.expect_response(lambda response: "/api/v1/index?frequency=monthly" in response.url) as reply:
            page.get_by_label("Monthly").check()
        series = reply.value.json()["points"]
        expect(page.locator("#index-table tbody tr")).to_have_count(len(series))
        page.wait_for_function(
            "points => JSON.stringify(document.querySelector('#trend').data?.[0].y) === JSON.stringify(points)",
            arg=[point["index"] for point in series],
        )
        exported = page.request.get(origin + page.locator("#export").get_attribute("href"))
        if [row["index"] for row in csv.DictReader(io.StringIO(exported.text()))] != [
            "" if point["index"] is None else str(point["index"]) for point in series
        ]:
            raise ValueError("CSV index values differ from API values")
        page.set_viewport_size({"width": 390, "height": 844})
        page.wait_for_function("document.documentElement.scrollWidth <= innerWidth")
        if errors:
            raise ValueError(f"Dashboard script error: {errors}")
        browser.close()
    return shots, results, headline


def rgb(hexcode):
    return RGBColor.from_string(hexcode.lstrip("#"))


def rect(slide, x, y, w, h, color, line=None, shape=MSO_SHAPE.RECTANGLE):
    box = slide.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
    box.fill.solid()
    box.fill.fore_color.rgb = rgb(color)
    if line:
        box.line.color.rgb = rgb(line)
        box.line.width = Pt(.75)
    else:
        box.line.fill.background()
    box.shadow.inherit = False
    return box


def text(slide, value, x, y, w, h, size=16, color=INK, bold=False, serif=False, link=None,
         align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, spacing=1.15):
    box = slide.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
    frame = box.text_frame
    frame.word_wrap = True
    frame.vertical_anchor = anchor
    frame.margin_top = frame.margin_bottom = frame.margin_left = frame.margin_right = 0
    for i, line in enumerate(value.split("\n")):
        paragraph = frame.paragraphs[0] if i == 0 else frame.add_paragraph()
        paragraph.alignment = align
        paragraph.line_spacing = spacing
        run = paragraph.add_run()
        run.text = line
        if link:
            run.hyperlink.address = link
        run.font.name = SERIF if serif else SANS
        run.font.size = Pt(size)
        run.font.bold = bold
        run.font.color.rgb = rgb(color)
    return box


def picture(slide, png, x, y, w, h):
    """Fit a screenshot inside the box, centred, with a hairline frame."""
    width, height = Image.open(io.BytesIO(png)).size
    scale = min(w / width, h / height)
    pw, ph = width * scale, height * scale
    pic = slide.shapes.add_picture(io.BytesIO(png), Inches(x + (w - pw) / 2), Inches(y + (h - ph) / 2), Inches(pw), Inches(ph))
    pic.line.color.rgb = rgb(LINE)
    pic.line.width = Pt(.75)
    return pic


def slide_shell(deck, number, eyebrow, title, sources=()):
    slide = deck.slides.add_slide(deck.slide_layouts[6])
    slide.background.fill.solid()
    slide.background.fill.fore_color.rgb = rgb(PAPER)
    text(slide, f"{number:02}", .7, .52, .6, .3, 11, ACCENT, True)
    text(slide, eyebrow, 1.12, .52, 8, .3, 11, MUTED, True)
    text(slide, title, .7, .86, 11.9, 1.0, 32, INK, serif=True, spacing=1.0)
    rect(slide, .7, 6.98, 11.93, .012, LINE)
    text(slide, "APIx · India Airfare Price Index", .7, 7.07, 4, .24, 9.5, MUTED)
    text(slide, "Synthetic demo data", 10.63, 7.07, 2, .24, 9.5, WARN_INK, True, align=PP_ALIGN.RIGHT)
    x = 4.1
    for label, url in sources:
        width = .25 + len(label) * .068
        text(slide, label, x, 7.07, width, .24, 9.5, ACCENT, link=url)
        x += width + .12
    return slide


def card(slide, x, y, w, h, heading, body, fill=SURFACE, size=15):
    rect(slide, x, y, w, h, fill, LINE if fill == SURFACE else None)
    text(slide, heading, x + .28, y + .26, w - .56, .4, 17, ACCENT if fill != INK else SURFACE, True)
    text(slide, body, x + .28, y + .78, w - .56, h - .95, size, INK, spacing=1.2)


def build(shots, results, headline):
    deck = Presentation()
    deck.slide_width, deck.slide_height = Inches(13.333), Inches(7.5)
    deck.core_properties.title = "India Airfare Price Index"
    deck.core_properties.subject = "SIH26056 · MoSPI · Prototype demonstration"

    # 1. Title
    s = deck.slides.add_slide(deck.slide_layouts[6])
    s.background.fill.solid()
    s.background.fill.fore_color.rgb = rgb(PAPER)
    rect(s, 0, 0, .18, 7.5, ACCENT)
    text(s, "Smart India Hackathon · SIH26056 · MoSPI", .9, .8, 8, .3, 12, MUTED, True)
    text(s, "India Airfare\nPrice Index", .86, 1.45, 7.4, 2.6, 64, INK, serif=True, spacing=.95)
    text(s, "A daily, fixed-basket measure of what travellers pay for domestic flights, built to support CPI analysis.",
         .9, 4.35, 6.6, 1.0, 19, MUTED, spacing=1.25)
    rect(s, 8.55, 1.45, 3.95, 4.3, SURFACE, LINE)
    text(s, "Headline index", 8.9, 1.8, 3.3, .3, 12, MUTED, True)
    text(s, headline["index"], 8.85, 2.15, 3.4, 1.4, 72, INK, serif=True, spacing=.9)
    text(s, f"Latest reading · {headline['day']}", 8.9, 3.55, 3.3, .3, 12, MUTED)
    rect(s, 8.9, 4.05, 3.25, .012, LINE)
    text(s, "12 directional routes\n6 booking windows\n365 days of history", 8.9, 4.25, 3.3, 1.2, 15, INK, spacing=1.3)
    text(s, "Working prototype · Synthetic demo data", .9, 6.55, 7, .3, 12, WARN_INK, True)

    # 2. Problem
    s = slide_shell(deck, 2, "The problem", "CPI airfares are collected by hand. Fares move by the hour.",
                    [("SIH26056 brief", SIH), ("MoSPI CPI release", CPI), ("Expert Group report", MO)])
    for i, (figure, caption) in enumerate([
        ("90%+", "of domestic air tickets in India are now sold online, through airline sites and travel aggregators."),
        ("200–400%", "is how far the price of one route can swing in a single day under dynamic pricing."),
        ("T+21", "is the advance-purchase window MoSPI's Expert Group recommends for pricing domestic air travel."),
    ]):
        x = .7 + i * 4.03
        rect(s, x, 2.25, 3.83, 3.6, SURFACE, LINE)
        text(s, figure, x + .3, 2.55, 3.3, 1.0, 46, ACCENT, serif=True)
        text(s, caption, x + .3, 3.75, 3.25, 1.8, 15.5, INK, spacing=1.25)
    text(s, "Manual price collection from a few outlets cannot see this. The index needs automated, high-frequency quotes.",
         .7, 6.18, 11.9, .5, 16, MUTED)

    # 3. What we built
    s = slide_shell(deck, 3, "What we built", "From a rendered fare page to a published index", [("SIH26056 brief", SIH)])
    steps = [("Collect", "Playwright renders airline and aggregator result pages in Chromium and reads every fare card. Runs daily on a schedule."),
             ("Clean", "Fares are split into base, tax, UDF and fees in paise. Duplicates dropped, sold-out and failed searches kept distinct."),
             ("Calculate", "Each cell is compared with its own February reference median. Coverage below 80% withholds the result."),
             ("Publish", "FastAPI serves JSON and CSV. The dashboard draws the same numbers, verified against the API.")]
    for i, (heading, body) in enumerate(steps):
        x = .7 + i * 3.02
        rect(s, x, 2.2, 2.82, 3.55, ACCENT_SOFT if heading == "Calculate" else SURFACE, None if heading == "Calculate" else LINE)
        text(s, f"0{i + 1}", x + .28, 2.45, 1, .3, 12, ACCENT, True)
        text(s, heading, x + .28, 2.78, 2.3, .5, 22, INK, serif=True)
        text(s, body, x + .28, 3.45, 2.3, 2.2, 14, INK, spacing=1.25)
    text(s, "One adult · one-way · nonstop · economy · total payable INR · IST observation dates", .7, 6.18, 11.9, .4, 15, MUTED)

    # 4. Method
    s = slide_shell(deck, 4, "Index method", "Fixed booking windows keep every quote comparable",
                    [("MoSPI Expert Group", MO), ("BLS airline fares", "https://www.bls.gov/cpi/factsheets/airline-fares.htm")])
    rect(s, .7, 2.15, 7.3, 1.15, ACCENT_SOFT)
    text(s, "Headline basket", .98, 2.33, 4, .3, 12, ACCENT, True)
    text(s, "T+1 · T+7 · T+15 · T+30 · T+45", .98, 2.66, 6.8, .5, 24, INK, serif=True)
    rect(s, 8.2, 2.15, 4.43, 1.15, SURFACE, LINE)
    text(s, "Separate CPI comparison", 8.48, 2.33, 4, .3, 12, ACCENT, True)
    text(s, "T+21", 8.48, 2.66, 3.8, .5, 24, INK, serif=True)
    for i, line in enumerate([
        "Divide each cell's daily median fare by its 1–28 February reference median, × 100.",
        "Average the sources in each route and window, then weight routes and windows equally.",
        "Withhold any day below 80% basket coverage, and any week or month below 80% publishable days.",
        "Cross-check with a short Jevons link built only from flights seen on both days.",
    ]):
        y = 3.65 + i * .62
        text(s, f"0{i + 1}", .98, y, .5, .4, 13, ACCENT, True)
        text(s, line, 1.55, y - .03, 10.9, .5, 17, INK)
    text(s, "Price spikes are flagged for review, never deleted: real festival fares are part of inflation.", .7, 6.3, 11.9, .4, 14, MUTED)

    # 5. Dashboard
    s = slide_shell(deck, 5, "Working prototype", "One year of index readings, explained on one page")
    picture(s, shots["trend"], .7, 1.95, 8.3, 4.85)
    text(s, headline["summary"], 9.35, 2.05, 3.28, 1.6, 18, INK, serif=True, spacing=1.2)
    text(s, "Switch between daily, weekly and monthly readings, the T+21 CPI view, or a single route. "
            "Gaps are days withheld for low coverage. Every view downloads as CSV.",
         9.35, 3.85, 3.28, 2.0, 14, MUTED, spacing=1.3)

    # 6. Seasonality and lead time
    s = slide_shell(deck, 6, "Reading the market", "Festival peaks show up a month before the festival")
    picture(s, shots["analysis"], 4.45, 1.95, 8.18, 4.85)
    text(s, "The basket books up to 45 days ahead, so April already carries summer-holiday fares and September carries Diwali.",
         .7, 2.05, 3.45, 2.0, 17, INK, serif=True, spacing=1.2)
    text(s, "The heatmap shows which route and window moved on a given day. The lead-time curve gives the fare elasticity between booking windows.",
         .7, 4.1, 3.45, 2.0, 14, MUTED, spacing=1.3)

    # 7. Scenario checks
    s = slide_shell(deck, 7, "Validation", "Five known shocks, five correct answers")
    columns = [(.7, 3.6, "Scenario"), (4.3, 2.0, "Expected"), (6.3, 1.9, "Index"), (8.2, 1.7, "Jevons"), (9.9, 1.5, "Coverage")]
    for x, w, label in columns:
        text(s, label, x + .16, 2.05, w, .3, 12, MUTED, True)
    text(s, "Result", 11.56, 2.05, 1, .3, 12, MUTED, True)
    for row, values in enumerate(results):
        y = 2.45 + row * .6
        rect(s, .7, y, 11.93, .54, SURFACE if row % 2 == 0 else PAPER, LINE if row % 2 == 0 else None)
        for (x, w, _), value in zip(columns, values):
            text(s, value, x + .16, y, w - .2, .54, 15, INK, anchor=MSO_ANCHOR.MIDDLE)
        text(s, "✓ pass", 11.56, y, 1, .54, 14, ACCENT, True, anchor=MSO_ANCHOR.MIDDLE)
    text(s, "Festival spike: the drill-down traces the whole move to DEL–BOM at T+7, with all four quotes flagged for review.",
         .7, 5.6, 11.9, .4, 15, INK)
    text(s, "These checks run in the browser every time this deck is built. The automated test suite covers the same cases.",
         .7, 6.1, 11.9, .4, 14, MUTED)

    # 8. Data and ethics
    s = slide_shell(deck, 8, "Data and ethics", "Collect politely, or not at all", [("Akasa Air terms", "https://www.akasaair.com/quick-links/terms-and-conditions")])
    card(s, .7, 2.1, 5.85, 3.9, "Built-in safeguards",
         "Obey robots.txt and its crawl delay.\nAt least 10 seconds between requests to a site.\nStop the source on a CAPTCHA, a 403 or a 429.\nNo CAPTCHA solving, no IP rotation, no bot-check evasion.")
    card(s, 6.78, 2.1, 5.85, 3.9, "Why the demo is synthetic",
         "Airline and aggregator terms restrict automated collection, and Amadeus closed its free API in July 2026. "
         "Until a source grants written permission, the pipeline runs on generated fares with realistic festival and monsoon seasons, "
         "labelled as synthetic everywhere.", fill=ACCENT_SOFT)
    text(s, "The live collector plugs into the same safeguards and stores real quotes in a separate database.", .7, 6.25, 11.9, .4, 14, MUTED)

    # 9. Status against the brief
    s = slide_shell(deck, 9, "Status against the brief", "The engine is complete. Real data is the remaining gate.",
                    [("SIH26056 brief", SIH), ("DGCA tariff monitoring", DGCA)])
    rect(s, .7, 2.05, 7.2, 4.6, SURFACE, LINE)
    text(s, "Built and tested", 1.0, 2.3, 6, .35, 17, ACCENT, True)
    text(s, "Playwright collection with daily scheduling\n12-route basket with T+1 to T+45 windows\nCleaned, de-duplicated fare database in paise\n"
            "Daily, weekly and monthly index with coverage rules\nTrend, route heatmap, lead-time elasticity\nJSON and CSV API with documentation\n"
            "Ethical-collection safeguards and DGCA backtest tool", 1.0, 2.85, 6.6, 3.7, 15, INK, spacing=1.45)
    rect(s, 8.1, 2.05, 4.53, 4.6, WARN_BG)
    text(s, "Waiting on data", 8.4, 2.3, 4, .35, 17, WARN_INK, True)
    text(s, "Permission for a live fare source\n30 days of real quotes for the DGCA backtest\nDGCA route-month average fares\nPSD route weights from MoSPI",
         8.4, 2.85, 3.95, 3.7, 15, INK, spacing=1.45)

    # 10. Next steps
    s = slide_shell(deck, 10, "Next steps", "From prototype to a measured pilot")
    for i, (heading, body) in enumerate([
        ("Secure data access", "Ask MoSPI to broker access, and request written permission from Akasa Air for rate-limited research collection."),
        ("Collect 30 days", "Run the daily collector into a separate live database, behind the robots.txt and rate-limit safeguards."),
        ("Benchmark and weight", "Compare route-months with DGCA average fares, then replace equal weights with MoSPI's PSD weights."),
    ]):
        y = 2.1 + i * 1.45
        text(s, f"0{i + 1}", .7, y, .8, .6, 30, ACCENT, serif=True)
        text(s, heading, 1.65, y + .05, 3.6, .5, 21, INK, serif=True)
        text(s, body, 5.4, y + .08, 7.2, 1.1, 15.5, INK, spacing=1.25)
        if i < 2:
            rect(s, .7, y + 1.22, 11.93, .012, LINE)
    deck.save(HERE / "India Airfare Price Index.pptx")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--url", default="http://127.0.0.1:8765")
    args = parser.parse_args()
    build(*capture(args.url))
