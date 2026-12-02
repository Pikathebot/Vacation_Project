const element = id => document.getElementById(id);
const text = (id, value) => { element(id).textContent = value; };
const choice = name => document.querySelector(`input[name="${name}"]:checked`).value;
const api = "/api/v1";
const ink = "#1b1f1d", muted = "#5b625d", faint = "#868b84", line = "#e3ddd0", surface = "#fffdf8";
const accent = "#1f5f56", ochre = "#a2612a";
const format = new Intl.NumberFormat("en-IN", {maximumFractionDigits: 4});
const metric = new Intl.NumberFormat("en-IN", {maximumFractionDigits: 2});
const short = new Intl.NumberFormat("en-IN", {maximumFractionDigits: 1, minimumFractionDigits: 1});
const percent = new Intl.NumberFormat("en-IN", {style: "percent", maximumFractionDigits: 1});
const inr = new Intl.NumberFormat("en-IN", {style: "currency", currency: "INR"});
const dateFormat = new Intl.DateTimeFormat("en-IN", {day: "numeric", month: "short", year: "numeric", timeZone: "UTC"});
const plotOptions = {responsive: true, displayModeBar: false};
const axis = {gridcolor: line, linecolor: line, zeroline: false, tickfont: {color: muted}, automargin: true};
const style = {
  autosize: true, margin: {l: 48, r: 16, t: 12, b: 36}, paper_bgcolor: surface, plot_bgcolor: surface,
  font: {family: "Geist, Segoe UI, sans-serif", size: 12.5, color: muted},
  hoverlabel: {bgcolor: surface, bordercolor: "#cdc5b3", font: {family: "Geist, Segoe UI, sans-serif", size: 13, color: ink}},
};
let basket;
let trendRequest = 0;
let detailRequest = 0;
let explanation;
let lastTask;

const number = value => value == null ? "—" : format.format(value);
const money = paise => paise == null ? "—" : inr.format(paise / 100);
const change = (value, unit) => value == null ? "—" : `${value > 0 ? "+" : ""}${format.format(value)}${unit}`;
const niceDate = iso => iso ? dateFormat.format(new Date(`${iso}T00:00:00Z`)) : "—";
const shiftDate = (iso, days) => new Date(Date.parse(`${iso}T00:00:00Z`) + days * 864e5).toISOString().slice(0, 10);

async function fetchJson(url) {
  const response = await fetch(url);
  if (!response.ok) {
    const error = await response.json().catch(() => ({}));
    throw new Error(typeof error.detail === "string" ? error.detail : `Request failed (${response.status}). Check that the demo server is running.`);
  }
  return response.json();
}

// Each value is text, or {text, cls} for a styled cell; classes apply per column.
function renderRows(table, rows, classes = []) {
  table.replaceChildren();
  for (const row of rows) {
    const tr = table.insertRow();
    row.forEach((value, i) => {
      const cell = tr.insertCell();
      const styled = value !== null && typeof value === "object";
      cell.textContent = styled ? value.text : value;
      if (styled && value.cls) cell.classList.add(value.cls);
      if (classes[i]) cell.classList.add(classes[i]);
    });
  }
}

function makeIndexTable(points) {
  const table = document.createElement("table");
  const heading = table.createTHead().insertRow();
  ["Period start", "Index", "Cell coverage", "Publishable days", "Flagged quotes"].forEach((title, i) => {
    const th = document.createElement("th");
    th.textContent = title;
    if (i) th.className = "num";
    heading.append(th);
  });
  renderRows(table.createTBody(), [...points].reverse().map(point => [
    point.start, point.index ?? {text: "Suppressed", cls: "suppressed"}, percent.format(point.cell_coverage),
    `${point.publishable_days}/${point.expected_days}`, point.flagged_quotes,
  ]), ["", "num", "num", "num", "num"]);
  element("index-table").replaceChildren(table);
}

function renderHero(points) {
  const published = points.filter(point => point.index != null);
  const latest = points.at(-1);
  const current = latest?.index;
  const previous = published.filter(point => point.start < latest?.start).at(-1);
  text("latest", current == null ? "—" : short.format(current));
  text("latest-day", niceDate(latest?.start));
  const coverage = latest?.cell_coverage ?? 0;
  text("coverage", percent.format(coverage));
  element("coverage-bar").style.width = `${Math.min(coverage, 1) * 100}%`;
  const delta = element("latest-change");
  if (current != null && previous) {
    const move = current - previous.index;
    delta.textContent = `${move >= 0 ? "▲ +" : "▼ −"}${short.format(Math.abs(move))} pts vs ${niceDate(previous.start)}`;
    delta.dataset.sign = move >= 0 ? "up" : "down";
  } else {
    delta.textContent = "";
  }
  const reference = element("reference").textContent;
  text("latest-summary", current == null
    ? "The latest day is withheld because basket coverage fell below 80%."
    : `Fares in the headline basket are ${short.format(Math.abs(current - 100))}% ${current >= 100 ? "above" : "below"} the ${reference} reference.`);
}

async function updateTrend(initial) {
  const request = ++trendRequest;
  const params = new URLSearchParams({frequency: choice("frequency"), view: choice("view")});
  if (element("route").value) params.set("route", element("route").value);
  const series = initial ?? await fetchJson(`${api}/index?${params}`);
  if (request !== trendRequest) return;
  element("export").href = `${api}/index.csv?${params}`;
  makeIndexTable(series.points);
  const daily = series.frequency === "daily";
  const hover = {daily: "%{x|%d %b %Y}", weekly: "Week of %{x|%d %b %Y}", monthly: "%{x|%B %Y}"}[series.frequency];
  await Plotly.react("trend", [{
    x: series.points.map(point => point.start), y: series.points.map(point => point.index),
    type: "scatter", mode: daily ? "lines" : "lines+markers", line: {color: accent, width: 2, shape: "linear"},
    marker: {size: 8, color: accent, line: {color: surface, width: 2}},
    hovertemplate: `${hover}<br><b>Index %{y:.2f}</b><extra></extra>`,
  }], {
    ...style, hovermode: "x",
    xaxis: {...axis, type: "date", tickformat: series.frequency === "monthly" ? "%b %Y" : "%d %b", showspikes: true,
      spikemode: "across", spikethickness: 1, spikecolor: faint, spikedash: "solid", showgrid: false},
    yaxis: {...axis, ticksuffix: " "},
    shapes: [{type: "line", xref: "paper", x0: 0, x1: 1, y0: 100, y1: 100, line: {color: faint, dash: "dot", width: 1}}],
    annotations: [{xref: "paper", x: 0, y: 100, yanchor: "bottom", xanchor: "left", showarrow: false,
      text: "Reference = 100", font: {size: 11.5, color: muted}}],
  }, plotOptions);
}

function renderDrivers(detail) {
  const list = element("driver-top");
  const top = detail.groups.filter(group => group.contribution_points).slice(0, 6);
  if (!top.length) {
    const empty = document.createElement("li");
    empty.className = "driver-empty";
    empty.textContent = detail.headline_index == null ? "No contributions: the index is withheld on this date." : "No route moved the index on this date.";
    list.replaceChildren(empty);
    return;
  }
  const scale = Math.max(...top.map(group => Math.abs(group.contribution_points)));
  list.replaceChildren(...top.map(group => {
    const item = document.createElement("li");
    const label = document.createElement("span");
    label.textContent = `${group.route} · T+${group.horizon}`;
    const track = document.createElement("span");
    track.className = "track";
    const bar = document.createElement("span");
    bar.className = "bar";
    const width = Math.abs(group.contribution_points) / scale * 50;
    bar.dataset.sign = group.contribution_points >= 0 ? "up" : "down";
    bar.style.left = `${group.contribution_points >= 0 ? 50 : 50 - width}%`;
    bar.style.width = `${width}%`;
    track.append(bar);
    const value = document.createElement("span");
    value.className = "value";
    value.textContent = `${change(Math.round(group.contribution_points * 100) / 100, "")} pts`;
    item.append(label, track, value);
    return item;
  }));
}

async function updateDetails() {
  const request = ++detailRequest;
  const day = element("day");
  if (!day.value) return;
  element("day-prev").disabled = day.value <= day.min;
  element("day-next").disabled = day.value >= day.max;
  element("daily").setAttribute("aria-busy", "true");
  const query = new URLSearchParams({day: day.value});
  const [snapshot, collection, detail] = await Promise.all([
    fetchJson(`${api}/snapshot?${query}`), fetchJson(`${api}/collection-status?${query}`),
    fetchJson(`${api}/explain?${query}`),
  ]).finally(() => { if (request === detailRequest) element("daily").removeAttribute("aria-busy"); });
  if (request !== detailRequest) return;
  renderExplanation(detail);
  const horizons = basket.headline_horizons.map(days => `T+${days}`);
  const matrix = new Map(snapshot.heatmap.map(cell => [`${cell.route}:${cell.horizon}`, cell.index]));
  renderRows(element("source-rows"), collection.sources.map(source => [
    source.source === "ota" ? "Travel aggregator (fixture)" : "Airline (fixture)",
    source.available, source.sold_out, source.unavailable, source.failed, source.unattempted,
    niceDate(source.last_sample), source.last_sample_collected_at_utc?.replace("T", " ").slice(0, 16) ?? "—",
  ]), ["", "num", "num", "num", "num", "num"]);
  await Promise.all([
    Plotly.react("heatmap", [{
      type: "heatmap", x: horizons, y: basket.routes,
      z: basket.routes.map(route => basket.headline_horizons.map(horizon => matrix.get(`${route}:${horizon}`))),
      zmid: 100, colorscale: [[0, ochre], [0.5, "#ebe7df"], [1, accent]], xgap: 2, ygap: 2,
      texttemplate: "%{z:.0f}", textfont: {size: 11.5},
      colorbar: {thickness: 8, outlinewidth: 0, tickfont: {color: muted}, title: {text: "Index", font: {size: 12, color: muted}}},
      hoverongaps: false, hovertemplate: "%{y} · %{x}<br><b>Index %{z:.2f}</b><extra></extra>",
    }], {...style, margin: {l: 70, r: 8, t: 8, b: 32},
      xaxis: {...axis, showgrid: false, side: "top"}, yaxis: {...axis, showgrid: false, autorange: "reversed"}}, plotOptions),
    Plotly.react("lead", [{
      type: "scatter", mode: "lines+markers", x: basket.horizons,
      y: snapshot.lead_time.map(point => point.fare_inr), line: {color: accent, width: 2},
      marker: {size: 9, color: accent, line: {color: surface, width: 2}},
      customdata: snapshot.lead_time.map(point => point.elasticity === null ? "—" : point.elasticity.toFixed(2)),
      hovertemplate: "T+%{x} days<br><b>₹%{y:,.0f}</b> median fare<br>Elasticity vs shorter window: %{customdata}<extra></extra>",
    }], {...style, margin: {l: 64, r: 16, t: 12, b: 44}, hovermode: "closest",
      xaxis: {...axis, showgrid: false, tickvals: basket.horizons, ticktext: basket.horizons.map(days => `T+${days}`),
        title: {text: "Days before departure", font: {size: 12, color: muted}}},
      yaxis: {...axis, tickprefix: "₹", separatethousands: true}}, plotOptions),
  ]);
}

function renderFareBreakdown() {
  const group = explanation?.groups[Number(element("fare-cell").value)];
  if (!group) return;
  text("fare-comparison", group.sources.map(source =>
    `${source.carrier}: ${money(source.observed_median_paise)} observed vs ${money(source.reference_median_paise)} reference, ${source.matched_flights} matched flights`
  ).join(" · "));
  renderRows(element("fare-rows"), group.sources.flatMap(source => source.quotes.length ?
    source.quotes.map(quote => [`${source.source} · ${source.carrier}`,
      quote.flagged ? {text: `${quote.flight} · flagged`, cls: "flagged"} : quote.flight,
      money(quote.base), money(quote.tax), money(quote.udf), money(quote.fee), money(quote.total)]) :
    [[`${source.source} · ${source.carrier}`, {text: source.status.replaceAll("_", " "), cls: "suppressed"}, "—", "—", "—", "—", "—"]]),
  ["", "", "num", "num", "num", "num", "num"]);
}

function renderExplanation(detail) {
  explanation = detail;
  const scenario = detail.scenario;
  const move = detail.headline_index == null || detail.prior_headline_index == null ?
    null : detail.headline_index - detail.prior_headline_index;
  const jevons = detail.short_jevons_link == null ? null : detail.short_jevons_link - 100;
  const threshold = percent.format(basket.minimum_coverage);
  const expected = scenario?.expected_index;
  text("scenario-note", scenario ? `${scenario.label}. ${scenario.description}${expected == null ? "" : ` Expected index ${expected}.`}`
    : `Showing ${niceDate(detail.day)}. Pick a scenario to see how the index responds to a known change.`);
  for (const button of element("scenarios").children) {
    button.setAttribute("aria-pressed", String(button.dataset.day === detail.day));
  }
  const rounded = value => value == null ? null : Number(metric.format(value).replaceAll(",", ""));
  text("scenario-index", detail.headline_index == null ? "Suppressed" : metric.format(detail.headline_index));
  text("scenario-move", move == null ? "No publishable day-to-day comparison" : `${change(rounded(move), " points")} vs previous day`);
  text("scenario-jevons", jevons == null ? "Suppressed" : change(rounded(jevons), "%"));
  text("scenario-matched", `${percent.format(detail.matched_coverage)} matched coverage vs previous day`);
  text("scenario-coverage", percent.format(detail.coverage));
  text("scenario-cells", `${detail.missing_cells} of ${detail.expected_cells} cells missing · ${threshold} to publish`);
  text("scenario-flags", detail.flagged_quotes);
  text("driver-basis", detail.headline_index == null ? "Coverage is too low to publish contributions. Inspect the fares below for source status." :
    detail.contribution_basis === "previous_day" ? `Largest contributions to the change since ${niceDate(detail.prior_day)}, in index points.` :
      "Largest contributions to the difference from the reference level of 100, in index points.");
  renderDrivers(detail);
  renderRows(element("driver-rows"), detail.groups.map(group => [group.route, `T+${group.horizon}`,
    number(group.relative), change(group.contribution_points, ""), group.missing_cells, group.flagged_quotes]),
  ["", "", "num", "num", "num", "num"]);
  const fareCell = element("fare-cell");
  const selected = fareCell.selectedOptions[0]?.textContent;
  fareCell.replaceChildren(...detail.groups.map((group, i) => new Option(`${group.route} · T+${group.horizon}`, i)));
  const keep = [...fareCell.options].find(option => option.textContent === selected);
  if (keep) keep.selected = true;
  renderFareBreakdown();
}

function trackSections() {
  const links = [...document.querySelectorAll(".sections a")];
  const observer = new IntersectionObserver(entries => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      links.forEach(link => link.setAttribute("aria-current", String(link.hash === `#${entry.target.id}`)));
    }
  }, {rootMargin: "-40% 0px -55% 0px"});
  links.forEach(link => { const target = document.querySelector(link.hash); if (target) observer.observe(target); });
}

async function init() {
  await document.fonts?.ready;
  let series, presets;
  [basket, series, presets] = await Promise.all([
    fetchJson(`${api}/basket`), fetchJson(`${api}/index`), fetchJson(`${api}/scenarios`),
  ]);
  const refDate = new Date(`${basket.reference_start}T00:00:00Z`);
  const month = new Intl.DateTimeFormat("en-IN", {month: "short", timeZone: "UTC"}).format(refDate);
  text("reference", `${refDate.getUTCDate()}–${Number(basket.reference_end.slice(-2))} ${month} ${refDate.getUTCFullYear()}`);
  text("basket-version", `Basket ${basket.basket_version}`);
  text("routes-count", basket.routes.length);
  renderHero(series.points);
  basket.routes.forEach(route => element("route").add(new Option(route, route)));
  const day = element("day");
  day.min = basket.reference_start;
  day.max = day.value = series.last_sample_day;
  const goTo = value => {
    if (!value || value < day.min || value > day.max) return;
    day.value = value;
    run(updateDetails);
  };
  for (const scenario of presets.scenarios) {
    const button = document.createElement("button");
    button.type = "button";
    button.textContent = scenario.label;
    button.dataset.day = scenario.day;
    button.setAttribute("aria-pressed", "false");
    button.addEventListener("click", () => goTo(scenario.day));
    element("scenarios").append(button);
  }
  element("day-prev").addEventListener("click", () => goTo(shiftDate(day.value, -1)));
  element("day-next").addEventListener("click", () => goTo(shiftDate(day.value, 1)));
  element("day-latest").addEventListener("click", () => goTo(day.max));
  element("fare-cell").addEventListener("change", renderFareBreakdown);
  ["frequency", "view", "route"].forEach(id => element(id).addEventListener("change", () => run(updateTrend)));
  day.addEventListener("change", () => run(updateDetails));
  trackSections();
  await Promise.all([updateTrend(series), updateDetails()]);
  document.documentElement.dataset.ready = "true";
}

async function run(task) {
  lastTask = task;
  element("error").hidden = true;
  try {
    await task();
  } catch (error) {
    text("error-message", error.message);
    element("error").hidden = false;
  }
}

element("retry").addEventListener("click", () => run(basket ? lastTask : init));
run(init);
