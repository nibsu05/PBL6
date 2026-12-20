"use strict";

const element = (id) => document.getElementById(id);
const rainBins = [
  {limit: 1, label: "Không hoặc rất ít mưa", range: "<1", color: "#d7edf4"},
  {limit: 10, label: "Mưa nhỏ", range: "1–<10", color: "#9ad5df"},
  {limit: 25, label: "Mưa vừa", range: "10–<25", color: "#50b4bd"},
  {limit: 50, label: "Mưa khá to", range: "25–<50", color: "#147f92"},
  {limit: 100, label: "Mưa to", range: "50–<100", color: "#355597"},
  {limit: Infinity, label: "Mưa rất to", range: "≥100", color: "#332552"},
];
const hourlyRainBins = [
  {limit: .1, label: "Không mưa", range: "<0,1", color: "#d7edf4"},
  {limit: 1, label: "Mưa nhỏ", range: "0,1–<1", color: "#9ad5df"},
  {limit: 5, label: "Mưa vừa", range: "1–<5", color: "#50b4bd"},
  {limit: 10, label: "Mưa to", range: "5–<10", color: "#147f92"},
  {limit: Infinity, label: "Mưa rất to", range: "≥10", color: "#355597"},
];
const differenceBins = [
  {match: (value) => value <= -50, label: "Thiếu ≥50", color: "#28577a"},
  {match: (value) => value < -10, label: "Thiếu >10 đến <50", color: "#89beda"},
  {match: (value) => value <= 10, label: "Lệch ≤10", color: "#e7eff2"},
  {match: (value) => value < 50, label: "Thừa >10 đến <50", color: "#f0ad73"},
  {match: () => true, label: "Thừa ≥50", color: "#aa451e"},
];
const hourlyDifferenceBins = [
  {match: (value) => value <= -5, label: "Thiếu ≥5", color: "#28577a"},
  {match: (value) => value < -1, label: "Thiếu >1 đến <5", color: "#89beda"},
  {match: (value) => value <= 1, label: "Lệch ≤1", color: "#e7eff2"},
  {match: (value) => value < 5, label: "Thừa >1 đến <5", color: "#f0ad73"},
  {match: () => true, label: "Thừa ≥5", color: "#aa451e"},
];
const probabilityBins = [
  {limit: 20, label: "0–<20", color: "#f4ebd8"},
  {limit: 40, label: "20–<40", color: "#efd093"},
  {limit: 60, label: "40–<60", color: "#d89d50"},
  {limit: 80, label: "60–<80", color: "#ac6532"},
  {limit: Infinity, label: "80–100", color: "#742c35"},
];
const rainLayers = {
  m5: {label: "M5-Vrain · thử nghiệm", field: "m5_vrain_mm"},
  lightgbm: {label: "LightGBM", field: "predicted_mm"},
  bilstm: {label: "Bi-LSTM R", field: "bilstm_mm"},
  persistence: {label: "Giữ mưa", field: "persistence_mm"},
  gfs: {label: "GFS", field: "gfs_mm"},
  vrain: {label: "Vrain", field: "observed_mm"},
};
const privateLayers = ["vrain", "difference"];
const amount = new Intl.NumberFormat("vi-VN", {maximumFractionDigits: 1});
const hourAmount = new Intl.NumberFormat("vi-VN", {maximumFractionDigits: 2});
const percent = new Intl.NumberFormat("vi-VN", {style: "percent", maximumFractionDigits: 1});
const clockTime = new Intl.DateTimeFormat("vi-VN", {
  timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  day: "2-digit", month: "2-digit", year: "numeric",
});
const timelineClock = new Intl.DateTimeFormat("vi-VN", {
  timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
});
const mapError = element("map-error");
const issueControl = element("issue");
const stationControl = element("station");
const scopeControl = element("station-scope");
const layerButtons = Array.from(document.querySelectorAll("[data-layer]"));
const viewButtons = Array.from(document.querySelectorAll("[data-view]"));
const {prepareAreas, summarizeArea, simplifyName, outlineMask} = window.PBL6Areas;
const {vietnamDay, todayHours, upcoming, history: weekTimeline, singleIssue} = window.PBL6Timeline;
const publication = window.PBL6PublishedForecast;
const areaPaths = new Map();
const areaCollator = new Intl.Collator("vi");
const hoangSaCode = "20333"; // Offshore and outside the default view of the station network.
let state;
let map;
let layer;
let areaLayer;
let markers = new Map();
let refreshing = false;
const narrow = window.matchMedia("(max-width: 680px)");

function add(parent, tag, text, className) {
  const child = document.createElement(tag);
  if (text !== undefined) child.textContent = text;
  if (className) child.className = className;
  parent.append(child);
  return child;
}

function option(select, id, label) {
  const item = add(select, "option", label);
  item.value = id;
}

function localTime(iso) {
  return clockTime.format(new Date(iso));
}

function hourly() {
  return currentWindow().hours === 1;
}

function observed() {
  return currentWindow().mode === "observed";
}

function periodName(window) {
  return (window.hours === 1 ? "Giờ " : "Ngày ") + window.horizon;
}

function activePeriodName() {
  if (state.timeView === "issue") return periodName(currentWindow());
  if (!hourly()) return dayName(currentWindow().end_utc);
  return state.activeSlot.key.startsWith("p") ? "Mưa giờ" : state.activeSlot.key.slice(1) + " giờ tới";
}

function windowLabel(window) {
  if (window.mode === "observed") return "Thực đo Vrain";
  if (window.mode === "supplemental") return "Dự báo tính bù";
  if (window.mode === "historical_replay") return "Phát lại lịch sử";
  return window.mode === "prospective" ? "Dự báo đã ghi" : "Chưa có số";
}

function validity(window) {
  return localTime(window.start_utc) + " → " + localTime(window.end_utc) + " (VN)";
}

function periodUnit() {
  return hourly() ? "mm/1 giờ" : "mm/24 giờ";
}

function modelLayers() {
  const window = currentWindow();
  if (!hourly()) return !publication || window.comparison ? ["lightgbm", "gfs"] : ["lightgbm"];
  const keys = ["lightgbm"];
  if (!publication) {
    if (window.points.some((point) => Number.isFinite(point.bilstm_mm))) keys.push("bilstm");
    if (window.points.some((point) => Number.isFinite(point.persistence_mm))) keys.push("persistence");
  }
  const exact = state.activeSlot.key === window.lead && ["h1", "h3", "h6"].includes(window.lead);
  if (exact && (publication ? window.comparison : window.points.some((p) => Number.isFinite(p.m5_vrain_mm)))) {
    keys.splice(1, 0, "m5");
  }
  return keys;
}

function activeModel() {
  const layers = modelLayers();
  return layers.includes(state.mapLayer) ? state.mapLayer : layers[0];
}

function forecastModel() {
  return layerLabel(activeModel());
}

function layerAllowed(key) {
  if (observed()) return key === "vrain";
  if (publication) return modelLayers().includes(key);
  if (privateLayers.includes(key)) return state.member;
  return modelLayers().includes(key) || (key === "probability" && !hourly());
}

function layerLabel(key) {
  return key === "lightgbm" ? (hourly() ? "LightGBM R" : "LightGBM B") : rainLayers[key].label;
}

function namedStation(id) {
  const station = state.stationById.get(id);
  return station && station.name !== id ? station.name + " · " + id : id;
}

function thresholds() {
  return hourly() ? [.1, 5] : [1, 10];
}

function unitValue(value, unit = " mm", signed = false) {
  return value === null ? "—" : formatAmount(value, signed) + unit;
}

function measurement(point, field) {
  return Number.isFinite(point?.[field]) ? point[field] : null;
}

function difference(point) {
  const prediction = measurement(point, rainLayers[activeModel()].field);
  const observed = measurement(point, "observed_mm");
  return prediction === null || observed === null ? null : prediction - observed;
}

function mapValue(point) {
  if (state.mapLayer === "difference") return difference(point);
  if (state.mapLayer === "probability") {
    const value = measurement(point, "probability_ge50");
    return value === null ? null : value * 100;
  }
  return measurement(point, rainLayers[state.mapLayer].field);
}

function formatAmount(value, signed = false) {
  if (value === null) return "—";
  const divisor = hourly() ? 100 : 10;
  const rounded = Math.round(Math.abs(value) * divisor) / divisor;
  const sign = rounded === 0 ? "" : value < 0 ? "−" : signed ? "+" : "";
  return sign + (hourly() ? hourAmount : amount).format(rounded);
}

function binsFor(kind) {
  if (kind === "probability") return probabilityBins;
  if (kind === "difference") return hourly() ? hourlyDifferenceBins : differenceBins;
  return hourly() ? hourlyRainBins : rainBins;
}

function binFor(value, kind = state.mapLayer) {
  if (value === null) return null;
  return binsFor(kind).find((bin) => bin.match ? bin.match(value) : value < bin.limit);
}

function makeLegend() {
  const list = element("legend-items");
  list.replaceChildren();
  const showDifference = state.mapLayer === "difference";
  const showProbability = state.mapLayer === "probability";
  const bins = binsFor(state.mapLayer);
  const areaView = state.view === "area";
  element("legend-title").textContent = showDifference ? "Sai lệch " + forecastModel() + " − Vrain"
    : showProbability ? "Xác suất dự báo" : "Mức mưa";
  element("legend-unit").textContent = showProbability ? "%" : periodUnit();
  const note = element("legend-note");
  note.textContent = showDifference
    ? (areaView ? "Lấy độ lệch lớn nhất tại trạm. Xanh là thiếu, cam là thừa." : "Xanh là dự báo thiếu. Cam là dự báo thừa.")
    : showProbability
      ? (areaView ? "Màu theo xác suất cao nhất trong các trạm thuộc khu vực." : "Khả năng đạt 50 mm trong 24 giờ tại mỗi trạm.")
      : areaView ? "Màu xã, phường theo trạm có lượng mưa cao nhất." : "Mỗi điểm biểu thị lượng mưa tại một trạm.";
  for (const bin of bins) {
    const item = add(list, "li");
    add(item, "span", "", "swatch").style.setProperty("--rain", bin.color);
    const descriptor = add(item, "span", bin.label);
    if (bin.range) add(descriptor, "small", bin.range);
  }
  const missing = add(list, "li");
  add(missing, "span", "", "swatch missing");
  add(missing, "span", "Chưa có số liệu");
}

function initMap() {
  if (!window.L) {
    mapError.textContent = "Không tải được bản đồ. Bạn vẫn có thể xem bảng khu vực hoặc chọn trạm.";
    mapError.hidden = false;
    return;
  }
  map = L.map("map", {zoomControl: false, minZoom: 4});
  L.control.zoom({position: "topright", zoomInTitle: "Phóng to", zoomOutTitle: "Thu nhỏ"}).addTo(map);
  const tiles = L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
    maxZoom: 19,
    noWrap: true,
    attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">OpenStreetMap</a>',
  });
  tiles.on("tileerror", () => {
    mapError.textContent = "Bản đồ nền tải chưa đủ. Lớp dự báo vẫn hiển thị.";
    mapError.hidden = false;
  });
  tiles.on("tileload", () => { mapError.hidden = true; });
  tiles.addTo(map);
  if (state.outline) {
    const pane = map.createPane("cityFocus");
    pane.style.zIndex = 350;
    pane.style.pointerEvents = "none";
    const styles = {pane: "cityFocus", interactive: false};
    const focus = L.layerGroup([
      L.geoJSON(outlineMask(state.outline), {...styles,
        style: {stroke: false, fillColor: "#eff4f6", fillOpacity: 1, fillRule: "evenodd"}}),
      L.geoJSON(state.outline, {...styles,
        style: {fill: false, color: "#254e61", weight: 2, opacity: .86}}),
    ]);
    const selector = element("map-extent");
    const buttons = [...selector.querySelectorAll("button")];
    const applyExtent = () => {
      if (state.extent === "city") focus.addTo(map);
      else focus.remove();
      for (const button of buttons) button.setAttribute("aria-pressed", String(button.dataset.extent === state.extent));
    };
    applyExtent();
    selector.hidden = false;
    for (const button of buttons) button.addEventListener("click", () => {
      if (button.dataset.extent === state.extent) return;
      state.extent = button.dataset.extent;
      applyExtent();
      if (state.extent === "city") fitMap();
      syncUrl();
    });
  }
  layer = L.layerGroup().addTo(map);
  if (state.areas.length) {
    areaLayer = L.geoJSON(state.areas.map(({feature}) => feature), {
      smoothFactor: 1,
      className: "ward-path",
      onEachFeature: (feature, path) => {
        const code = String(feature.properties.code);
        areaPaths.set(code, path);
        path.on("click", () => pickArea(code));
        path.bindTooltip(document.createTextNode(feature.properties.name), {className: "area-tooltip", sticky: true});
      },
    });
    map.attributionControl.addAttribution(
      'Ranh giới <a href="https://www.tinhthanhpho.com/tp-da-nang">tinhthanhpho.com</a> · <a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>'
    );
  }
  fitMap();
}

function mapPadding() {
  const timeline = element("timeline-panel");
  const bottom = timeline.hidden ? 72 : timeline.offsetHeight + 82;
  if (narrow.matches) return {paddingTopLeft: [25, 103], paddingBottomRight: [26, bottom]};
  const left = Math.max(35, ...["tools-panel", "rain-panel"].map((id) => element(id).offsetWidth + 33));
  const right = element("station-panel").hidden ? 46 : element("station-panel").offsetWidth + 33;
  return {paddingTopLeft: [left, 87], paddingBottomRight: [right, bottom]};
}

function fitMap() {
  if (!map) return;
  const coordinates = state.view === "area"
    ? state.areas.filter(({code}) => code !== hoangSaCode).flatMap(({bounds: [w, s, e, n]}) => [[s, w], [n, e]])
    : state.activeStations.map(({latitude, longitude}) => [latitude, longitude]);
  if (coordinates.length) map.fitBounds(coordinates, {...mapPadding(), maxZoom: 12, animate: false});
}

function showTools(open, focus = false) {
  element("tools-panel").hidden = !open;
  element("tools-toggle").setAttribute("aria-expanded", String(open));
  if (open) {
    showTimeline(false);
    showRain(false);
  }
  if (open && narrow.matches) {
    element("station-panel").hidden = true;
  }
  if (focus) element(open ? "close-tools" : "tools-toggle").focus();
}

function showRain(open, focus = false) {
  element("rain-panel").hidden = !open;
  element("rain-toggle").setAttribute("aria-expanded", String(open));
  if (open) {
    element("station-panel").hidden = true;
    showTools(false);
    if (narrow.matches) showTimeline(false);
  }
  if (focus) element(open ? "close-rain" : "rain-toggle").focus();
}

function showTimeline(open, focus = false) {
  const panel = element("timeline-panel");
  const button = element("timeline-toggle");
  panel.hidden = !open;
  button.setAttribute("aria-expanded", String(open));
  const label = open ? "Đóng lịch dự báo" : "Mở lịch dự báo";
  button.setAttribute("aria-label", label);
  button.title = label;
  document.querySelector(".map-shell").classList.toggle("timeline-open", open);
  if (open) {
    showTools(false);
    if (narrow.matches) {
      showRain(false);
      element("station-panel").hidden = true;
    }
  }
  if (focus) {
    const active = element("period-steps").querySelector('[aria-pressed="true"]') ?? element("close-timeline");
    (open ? active : button).focus({preventScroll: true});
  }
}

function changeView(view, fit = true) {
  if (publication || state.view === view || (view === "area" && !state.areas.length)) return;
  state.view = view;
  element("station-panel").hidden = true;
  showRain(view === "area" && !narrow.matches);
  renderMapLayer();
  if (fit) fitMap();
  syncUrl();
}

function showStation(id, pan = false) {
  if (!state.stationById.has(id)) return;
  state.stationId = id;
  changeView("station", false);
  if (narrow.matches) {
    showTools(false);
    showTimeline(false);
  }
  element("station-panel").hidden = false;
  renderStation();
  const marker = markers.get(id);
  if (pan && marker) {
    if (narrow.matches) {
      map.setView(marker.getLatLng(), map.getZoom(), {animate: false});
      map.panBy([0, 82], {animate: false});
    } else {
      map.panInside(marker.getLatLng(), {
        paddingTopLeft: [element("tools-panel").hidden ? 55 : 352, 145],
        paddingBottomRight: [350, 160],
      });
    }
  }
  syncUrl();
}

function syncUrl() {
  const url = new URL(window.location.href);
  if (state.extent === "full") url.searchParams.set("extent", "full");
  else url.searchParams.delete("extent");
  if (state.timeView === "issue") url.searchParams.set("issue", state.selectedIssue.id);
  else url.searchParams.delete("issue");
  if (state.timeView === "past") url.searchParams.set("rainDay", state.activeSlot.key);
  else url.searchParams.delete("rainDay");
  const earlier = state.timeView === "future" && state.activeSlot.key.startsWith("p");
  if (earlier) url.searchParams.set("rainHour", state.activeSlot.key.slice(1));
  else url.searchParams.delete("rainHour");
  url.searchParams.set("lead", earlier || state.timeView === "past" ? state.futureKey : state.activeSlot.key);
  url.searchParams.delete("day");
  if (state.scope === "all") url.searchParams.set("scope", "all");
  else url.searchParams.delete("scope");
  if (state.view === "station" && state.areas.length) url.searchParams.set("view", "station");
  else url.searchParams.delete("view");
  if (state.view === "area" && state.areaCode) url.searchParams.set("area", state.areaCode);
  else url.searchParams.delete("area");
  url.searchParams.delete("history");
  if (!element("station-panel").hidden && state.stationId) url.searchParams.set("station", state.stationId);
  else url.searchParams.delete("station");
  if (!observed() && state.mapLayer !== modelLayers()[0]) url.searchParams.set("layer", state.mapLayer);
  else url.searchParams.delete("layer");
  window.history.replaceState(null, "", url);
}

function currentWindow() {
  return state.activeSlot.window;
}

function updateScope() {
  if (publication) {
    const expected = currentWindow().scope ?? state.data.publication.slots[0].window.scope;
    scopeControl.options[0].textContent = "Trạm chung · " + expected;
    scopeControl.value = "common";
    return;
  }
  const shared = new Set(state.data.shared_stations);
  const useShared = state.scope === "common" && shared.size > 0;
  scopeControl.options[0].disabled = shared.size === 0;
  scopeControl.options[0].textContent = shared.size ? "Trạm chung · " + shared.size : "Chưa có tập trạm chung";
  scopeControl.value = useShared ? "common" : "all";
  const branch = hourly() ? "hourly" : "daily";
  state.activeStations = state.data.stations.filter(({station_id, [branch]: supported}) =>
    useShared ? shared.has(station_id) : observed() || supported);
  const active = new Set(state.activeStations.map(({station_id}) => station_id));
  const signature = state.activeStations.map(({station_id}) => station_id).join(",");
  if (signature === state.scopeSignature) return;
  state.scopeSignature = signature;
  state.areas = state.geometry.shapes.map((area) => ({...area, stationIds: area.stationIds.filter((id) => active.has(id))}));
  state.areaByCode = new Map(state.areas.map((area) => [area.code, area]));
  state.unmatched = state.geometry.unmatched.filter((id) => active.has(id));
  stationControl.replaceChildren();
  option(stationControl, "", "Chọn trạm");
  for (const {station_id} of state.activeStations) option(stationControl, station_id, namedStation(station_id));
}

function shortDate(value) {
  const key = vietnamDay(value);
  return key.slice(8) + "/" + key.slice(5, 7);
}

function dayName(value, now = Date.now()) {
  const days = Math.round((Date.parse(vietnamDay(value)) - Date.parse(vietnamDay(now))) / 86400000);
  return ({[-1]: "Hôm qua", 0: "Hôm nay", 1: "Ngày mai", 2: "Ngày kia"})[days] ?? shortDate(value);
}

function setTimeline() {
  const past = state.timeView === "past";
  const forward = state.timeView === "future";
  const now = publication ? Date.parse(state.data.publication.captured_utc) : Date.now();
  const previous = state.activeSlot?.window.mode;
  state.slots = past ? weekTimeline(state.data.snapshots, state.rainHistory, now)
    : forward ? state.data.publication?.slots ??
        todayHours(state.data.snapshots, state.rainHours, now).concat(upcoming(state.data.snapshots, now))
      : singleIssue(state.pinnedIssue);
  state.slots = state.slots.filter(({key}) => !["h2", "h4", "h5"].includes(key));
  const requested = state.slots.find(({key}) => key === state.slotKey);
  const choices = forward ? state.slots.filter(({key}) => !key.startsWith("p")) : state.slots;
  const available = choices.filter((slot) => slot.available && (!forward || !requested || slot.hours === requested.hours));
  const edge = past ? -1 : 0;
  const slot = requested ?? available.at(edge) ?? choices.at(edge);
  state.activeSlot = slot;
  state.selectedIssue = slot.issue ?? {id: "", issue_utc: slot.window.start_utc, windows: [slot.window]};
  if (forward && !slot.key.startsWith("p")) state.futureKey = slot.key;
  if (observed()) state.mapLayer = "vrain";
  else if (previous === "observed" || !state.mapLayer || state.autoModel) {
    const layers = modelLayers();
    state.mapLayer = layers.includes("m5") ? "m5" : layers[0];
  }
}

function chooseSlot(key) {
  if (state.activeSlot.key === key || !state.slots.some((slot) => slot.key === key)) return;
  state.slotKey = key;
  render();
}

function chooseIssue(issue, lead = currentWindow().lead) {
  if (!issue) return;
  state.timeView = "issue";
  state.pinnedIssue = issue;
  state.slotKey = lead;
  render();
}

function showFuture() {
  state.timeView = "future";
  state.slotKey = state.futureKey;
  render();
}

async function loadRainHistory() {
  if (publication || state.historyLoading) return;
  state.historyLoading = true;
  state.historyError = false;
  const feed = state.data;
  try {
    const result = await window.PBL6Portal.api("/api/rain-history");
    if (!Array.isArray(result.days) || !Array.isArray(result.hours)) throw new Error("Unexpected rain history format");
    state.rainHistory = result.days;
    state.rainHours = result.hours;
    state.rainHistoryHour = Math.floor(Date.now() / 3600000);
    state.rainHistoryFeed = feed;
  } catch {
    state.historyError = true;
  } finally {
    state.historyLoading = false;
    if (state.timeView !== "issue") render();
  }
}

function timelineKind() {
  if (state.timeView === "past") return "history";
  if (state.activeSlot.key.startsWith("p")) return "readings";
  return hourly() ? "hour" : "day";
}

function hasM5(window) {
  return window.hours === 1 && (publication ? window.comparison?.model === "M5-Vrain" :
    window.points.some((point) => Number.isFinite(point.m5_vrain_mm)));
}

function latestM5() {
  if (publication) return state.data.snapshots.find((issue) => issue.id === "m5-latest");
  return state.data.snapshots.find((issue) => issue.windows.some(hasM5));
}

function openM5() {
  state.autoModel = false;
  state.mapLayer = "m5";
  if (modelLayers().includes("m5")) {
    render();
  } else {
    const matching = state.slots.find((slot) => /^h[136]$/.test(slot.key) &&
      slot.key === slot.window.lead && hasM5(slot.window));
    const saved = latestM5();
    if (matching) chooseSlot(matching.key);
    else if (saved) chooseIssue(saved, saved.windows.find(hasM5).lead);
    else {
      state.timeView = "future";
      state.slotKey = "h1";
      render();
    }
  }
  showTimeline(true);
}

function renderTimeline() {
  const kind = timelineKind();
  const rail = element("period-steps");
  const slots = state.slots.filter(({key, hours}) =>
    kind === "readings" ? key.startsWith("p") : kind === "hour" ? hours === 1 && !key.startsWith("p") : hours === 24);
  const signature = JSON.stringify([kind, state.timeView, vietnamDay(Date.now()), slots.map(({key, window, fallback}) =>
    [key, window.mode, window.start_utc, window.end_utc, fallback])]);
  rail.dataset.kind = kind;
  if (rail.dataset.signature !== signature) {
    rail.dataset.signature = signature;
    rail.replaceChildren();
    for (const {key, hours, window, fallback} of slots) {
      const button = add(rail, "button", undefined, "time-slot");
      button.type = "button";
      button.dataset.slot = key;
      button.dataset.mode = window.mode;
      const forecastHour = hours === 1 && kind !== "readings";
      const title = forecastHour ? (state.timeView === "issue" ? periodName(window) : key.slice(1) + " giờ tới") :
        hours === 1 ? dayName(window.start_utc) : dayName(window.end_utc);
      const when = hours === 1
        ? timelineClock.format(new Date(window.start_utc)) + "–" + timelineClock.format(new Date(window.end_utc))
        : "Đến " + timelineClock.format(new Date(window.end_utc));
      const status = window.mode === "missing" ? "Chưa có số" : window.mode === "supplemental" ? "Tính bù" :
        fallback ? "Lượt trước" : window.mode === "observed" ? "Thực đo" : "";
      add(button, "strong", title);
      add(button, "span", when, "time-slot-clock");
      if (status) add(button, "small", status, "time-slot-status");
      button.title = [title, validity(window), status || windowLabel(window)].join(" · ");
      button.setAttribute("aria-label", button.title);
    }
  }
  const active = state.activeSlot.key;
  for (const button of rail.querySelectorAll("button[data-slot]")) {
    button.setAttribute("aria-pressed", String(button.dataset.slot === active));
  }
  for (const button of document.querySelectorAll("[data-timeline]")) {
    button.setAttribute("aria-pressed", String(button.dataset.timeline === kind));
    if (button.dataset.timeline === "readings") button.hidden = !state.rainHours.length;
  }
  const window = currentWindow();
  const recorded = state.mapLayer === "m5" ? window.comparison?.recorded_utc ?? window.m5_recorded_utc : window.recorded_utc;
  const stamp = element("timeline-update");
  const savedLabel = state.timeView === "issue" ? "Lượt đã lưu · " + localTime(state.selectedIssue.issue_utc) : "";
  stamp.textContent = savedLabel || (recorded ? "Ghi lúc " + localTime(recorded) :
    window.mode === "missing" ? "Chưa có dự báo cho kỳ này" : windowLabel(window));
  const models = element("timeline-models");
  models.hidden = !["hour", "day"].includes(kind);
  const choices = modelLayers();
  for (const button of models.querySelectorAll("[data-quick-model]")) {
    const model = button.dataset.quickModel;
    const offered = choices.includes(model);
    button.hidden = model === "m5" ? kind !== "hour" : !offered;
    button.disabled = model === "m5" && !offered && !latestM5();
    button.textContent = model === "m5" && !offered && latestM5() ? "Xem lượt M5 đã lưu" : layerLabel(model);
    button.setAttribute("aria-pressed", String(!button.hidden && state.mapLayer === model));
  }
  const count = publication ? window.comparison?.stations_with_forecast :
    window.points.filter((point) => Number.isFinite(point.m5_vrain_mm)).length;
  element("timeline-model-note").textContent = kind === "hour" ?
    (choices.includes("m5") ? "M5 có số cho " + count + "/56 trạm" : "Kỳ đang xem chưa có M5") : "";
  const historyStatus = element("timeline-error");
  historyStatus.hidden = kind !== "history" || (!state.historyError && slots.some(({available}) => available));
  historyStatus.textContent = "Chưa có số liệu cho các ngày này.";
}

function bindTimeline() {
  const rail = element("period-steps");
  const panel = element("timeline-panel");
  const shell = document.querySelector(".map-shell");
  new ResizeObserver(() => {
    if (!panel.hidden) shell.style.setProperty("--timeline-panel-height", panel.offsetHeight + "px");
  }).observe(panel);

  for (const button of document.querySelectorAll("[data-timeline]")) {
    button.addEventListener("click", () => {
      const kind = button.dataset.timeline;
      const previous = state.timeView;
      state.timeView = kind === "history" ? "past" : "future";
      state.slotKey = kind === "day" ? "d1" : kind === "hour" ? "h1" : null;
      if (kind === "readings") {
        const rows = todayHours(state.data.snapshots, state.rainHours, Date.now());
        state.slotKey = rows.filter(({available}) => available).at(-1)?.key ?? rows.at(-1)?.key ?? "h1";
      }
      if (kind !== "history" || previous !== "past") render();
      if (kind === "history") loadRainHistory();
    });
  }
  element("m5-shortcut").addEventListener("click", openM5);
  for (const button of document.querySelectorAll("[data-quick-model]")) {
    button.addEventListener("click", () => {
      if (button.dataset.quickModel === "m5") openM5();
      else {
        state.mapLayer = button.dataset.quickModel;
        state.autoModel = false;
        render();
      }
    });
  }

  const buttons = () => [...rail.querySelectorAll("button[data-slot]")];
  rail.addEventListener("click", (event) => {
    const button = event.target.closest("button[data-slot]");
    if (button) chooseSlot(button.dataset.slot);
  });
  rail.addEventListener("keydown", (event) => {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    const items = buttons();
    const at = items.indexOf(document.activeElement);
    if (at < 0) return;
    const next = event.key === "Home" ? 0 : event.key === "End" ? items.length - 1 :
      Math.max(0, Math.min(items.length - 1, at + (event.key === "ArrowLeft" ? -1 : 1)));
    event.preventDefault();
    chooseSlot(items[next].dataset.slot);
    items[next].focus();
  });
  let drag;
  rail.addEventListener("pointerdown", (event) => {
    if (event.isPrimary && event.button === 0 && ["hour", "day"].includes(rail.dataset.kind)) {
      drag = {id: event.pointerId, x: event.clientX};
    }
  });
  rail.addEventListener("pointermove", (event) => {
    if (drag?.id !== event.pointerId || Math.abs(event.clientX - drag.x) < 6) return;
    if (!rail.hasPointerCapture(event.pointerId)) rail.setPointerCapture(event.pointerId);
    const item = buttons().find((button) => {
      const bounds = button.getBoundingClientRect();
      return event.clientX >= bounds.left && event.clientX < bounds.right;
    });
    if (item) chooseSlot(item.dataset.slot);
  });
  for (const type of ["pointerup", "pointercancel"]) {
    window.addEventListener(type, (event) => { if (drag?.id === event.pointerId) drag = null; });
  }
}

function renderChart() {
  const chart = element("station-chart");
  chart.replaceChildren();
  if (observed() || currentWindow().mode === "missing") {
    chart.hidden = true;
    return;
  }
  const windows = state.selectedIssue.windows.filter((window) => window.hours === currentWindow().hours &&
      (window.hours !== 1 || ["h1", "h3", "h6"].includes(window.lead)))
    .map((window) => ({...window, point: window.points.find((point) => point.station_id === state.stationId)}));
  const primary = activeModel();
  const comparators = modelLayers().filter((key) => key !== primary);
  const keys = state.member ? [primary, "vrain"] : [primary];
  if (state.showComparators) keys.push(...comparators);
  const series = keys.map((key) => ({key, field: rainLayers[key].field, label: layerLabel(key)}));
  const values = windows.flatMap(({point}) => series.map(({field}) => measurement(point, field)));
  chart.hidden = values.every((value) => value === null);
  if (chart.hidden) return;
  const tick = hourly() ? 1 : 10;
  const max = Math.max(tick, Math.ceil(Math.max(...values.filter((value) => value !== null)) / tick) * tick);
  const caption = add(chart, "figcaption", undefined, "chart-heading");
  add(caption, "span", state.member ? "Dự báo và thực đo" : "Diễn biến dự báo");
  const toggle = add(caption, "button", state.showComparators ? "Ẩn đối chứng" : "Hiện đối chứng", "chart-toggle");
  toggle.type = "button";
  toggle.setAttribute("aria-pressed", String(Boolean(state.showComparators)));
  toggle.addEventListener("click", () => {
    state.showComparators = !state.showComparators;
    renderChart();
    chart.querySelector(".chart-toggle")?.focus();
  });
  add(chart, "p", "Lượt " + localTime(state.selectedIssue.issue_utc) + " (VN) · " + windowLabel(currentWindow()),
      "source-caption");
  const key = add(chart, "div", undefined, "chart-key");
  for (const {label, key: source} of series) {
    const item = add(key, "span");
    add(item, "i").style.setProperty("--series", "var(--series-" + source + ")");
    add(item, "span", label);
  }
  const axis = add(chart, "div", undefined, "chart-axis");
  add(axis, "span", "0");
  add(axis, "span", amount.format(max) + " " + periodUnit());
  for (const window of windows) {
    const {point} = window;
    const day = add(chart, "div", undefined, "chart-day");
    day.setAttribute("aria-current", String(window.lead === currentWindow().lead));
    const dayLabel = periodName(window);
    const control = add(day, "button", dayLabel, "chart-horizon");
    control.type = "button";
    control.dataset.chartLead = window.lead;
    control.title = localTime(window.start_utc) + " → " + localTime(window.end_utc) + " (VN)";
    control.setAttribute("aria-label", dayLabel + " · " + control.title);
    control.setAttribute("aria-pressed", String(window.lead === currentWindow().lead));
    add(control, "small", hourly() ? timelineClock.format(new Date(window.end_utc)) : shortDate(window.end_utc));
    control.addEventListener("click", () => {
      const match = state.slots.find((slot) => slot.available && slot.issue?.id === state.selectedIssue.id &&
        slot.window.lead === window.lead);
      if (match) chooseSlot(match.key);
      else chooseIssue(state.selectedIssue, window.lead);
      chart.querySelector(`[data-chart-lead="${window.lead}"]`)?.focus();
    });
    const group = add(day, "div", undefined, "chart-series");
    for (const {label, field, key: source} of series) {
      const value = measurement(point, field);
      const row = add(group, "div", undefined, "chart-row");
      const desc = dayLabel + " · " + label + " · " + (value === null ? "Thiếu mẫu" : formatAmount(value) + " " + periodUnit());
      row.title = desc;
      row.setAttribute("role", "img");
      row.setAttribute("aria-label", desc);
      const track = add(row, "div", undefined, value === null ? "chart-track chart-missing" : "chart-track");
      if (value !== null) {
        const bar = add(track, "span", undefined, "chart-bar");
        bar.style.setProperty("--extent", 100 * value / max + "%");
        bar.style.setProperty("--series", "var(--series-" + source + ")");
      }
      add(row, "span", formatAmount(value), "chart-number");
    }
    const predicted = measurement(point, rainLayers[primary].field);
    const observed = measurement(point, "observed_mm");
    if (state.member && predicted !== null && observed !== null) {
      add(group, "span", "Sai lệch " + formatAmount(predicted - observed, true) + " mm", "chart-delta");
    }
  }
  if (state.member && windows.every(({point}) => measurement(point, "observed_mm") === null)) {
    add(chart, "p", "Chưa có thực đo Vrain cho lượt này tại trạm.", "detail-note");
  }
}

function highlightStation() {
  for (const [id, marker] of markers) {
    const chosen = id === state.stationId;
    marker.getElement()?.classList.toggle("chosen", chosen);
    marker.getElement()?.setAttribute("aria-pressed", String(chosen));
    marker.setZIndexOffset(chosen ? 1000 : 0);
  }
}

function renderStation() {
  const window = currentWindow();
  stationControl.value = state.stationId;
  element("station-title").textContent = namedStation(state.stationId);
  element("station-day").textContent = activePeriodName() + " · " + window.hours + " giờ";
  const link = element("station-verify");
  const point = state.points.get(state.stationId);
  const detail = element("station-detail");
  detail.replaceChildren();
  if (observed()) {
    link.hidden = true;
    const depth = measurement(point, "observed_mm");
    add(detail, "p", "Mưa thực đo Vrain", "amount-label");
    const main = add(detail, "p", formatAmount(depth), "amount");
    if (depth !== null) add(main, "span", " " + periodUnit());
    else add(detail, "p", "Trạm chưa có đủ số đo cho kỳ này.", "detail-note");
    renderChart();
    highlightStation();
    return;
  }
  link.hidden = !state.member || hourly() || !window.has_truth;
  link.href = link.pathname + "?" + new URLSearchParams({issue: state.selectedIssue.id, day: String(window.horizon)});
  if (!point) {
    add(detail, "p", "Trạm này thiếu mẫu hợp lệ ở lần phát đã chọn.", "station-missing");
  } else {
    const probability = measurement(point, "probability_ge50");
    const observed = measurement(point, "observed_mm");
    const view = mapValue(point);
    const isProbability = state.mapLayer === "probability";
    const signed = state.mapLayer === "difference";
    const currentLabel = signed ? "Sai lệch " + forecastModel() + " − Vrain" : isProbability ? "Xác suất mưa ≥50 mm"
      : layerLabel(state.mapLayer);
    add(detail, "p", currentLabel, "amount-label");
    const main = add(detail, "p", formatAmount(view, signed), "amount");
    if (view !== null) add(main, "span", isProbability ? " %" : " " + periodUnit());
    const list = add(detail, "dl");
    const facts = modelLayers().map((key) => [key, layerLabel(key), unitValue(measurement(point, rainLayers[key].field))]);
    if (!hourly()) facts.push(
      ["probability", "Xác suất mưa ≥50 mm", probability === null ? "—" : percent.format(probability)]);
    if (state.member) facts.unshift(
      ["vrain", "Vrain thực đo", unitValue(observed)],
      ["difference", "Sai lệch " + forecastModel() + " − Vrain", unitValue(difference(point), " mm", true)],
    );
    for (const [type, name, value] of facts) {
      if (type === state.mapLayer) continue;
      const pair = add(list, "div");
      add(pair, "dt", name);
      add(pair, "dd", value);
    }
    if (state.member && observed === null) add(detail, "p", "Chưa có số đo đối chiếu cho kỳ này.", "detail-note");
    if (state.mapLayer === "lightgbm" && (hourly() || window.lead === "d1")) showOverlap(detail);
  }
  renderChart();
  highlightStation();
}

function showOverlap(detail) {
  const forecasts = state.selectedIssue.windows.slice(0, 7).map(({points}) =>
    measurement(points.find(({station_id}) => station_id === state.stationId), "predicted_mm"));
  if (forecasts.length !== 7 || !forecasts.every(Number.isFinite)) return;
  const [day] = forecasts.slice(-1);
  const hours = forecasts.slice(0, 6).reduce((total, value) => total + value, 0);
  const panel = add(detail, "details", undefined, "period-overlap");
  add(panel, "summary", "Đối chiếu sáu giờ đầu và Ngày 1");
  add(panel, "p", "Cộng sáu dự báo giờ của LightGBM R được " + hourAmount.format(hours) +
    " mm. LightGBM B dự báo " + hourAmount.format(day) + " mm cho 24 giờ từ cùng mốc phát.");
  if (hours - day > 1) add(panel, "p", "Hai mô hình dự báo độc lập. Tổng sáu giờ ở lượt này cao hơn dự báo Ngày 1.");
}

function renderPoints() {
  if (!layer) return;
  layer.clearLayers();
  markers = new Map();
  for (const station of state.activeStations) {
    const id = station.station_id;
    const value = mapValue(state.points.get(id));
    const showDifference = state.mapLayer === "difference";
    const showProbability = state.mapLayer === "probability";
    const bin = binFor(value);
    const icon = L.divIcon({
      className: "map-point" + (bin ? "" : " missing"),
      iconSize: [16, 16], iconAnchor: [8, 8],
    });
    const suffix = showProbability ? "%" : " mm";
    const name = namedStation(id) + (bin ? " · " + formatAmount(value, showDifference) + suffix : " · Thiếu mẫu");
    const marker = L.marker([station.latitude, station.longitude], {icon, title: name});
    marker.on("click", () => showStation(id, narrow.matches));
    marker.addTo(layer);
    const node = marker.getElement();
    node.style.setProperty("--rain", bin ? bin.color : "#f0f3f5");
    node.setAttribute("aria-label", name);
    marker.bindTooltip(document.createTextNode(name), {direction: "top", offset: [0, -7]});
    markers.set(id, marker);
  }
}

function updateAreaPaths() {
  if (!areaLayer || !map) return;
  for (const area of state.areas) {
    const path = areaPaths.get(area.code);
    const summary = state.displayAreas.get(area.code);
    const color = binFor(summary.value)?.color ?? "#bac6cd";
    const selected = state.areaCode === area.code;
    path.setStyle({
      color: selected ? "#123d4e" : "#3f6171", weight: selected ? 2.7 : 0.8,
      fillColor: color, fillOpacity: summary.valid ? .75 : .30,
      dashArray: summary.valid ? "" : "3 3",
    });
    if (selected) path.bringToFront();
    const tip = document.createElement("div");
    add(tip, "strong", area.name);
    const suffix = state.mapLayer === "probability" ? "%" : " mm";
    const amount = summary.valid ? unitValue(summary.value, suffix, state.mapLayer === "difference") + " · " +
      summary.valid + "/" + (summary.expected ?? area.stationIds.length) + " trạm" : "Chưa có số liệu";
    add(tip, "small", amount);
    path.setTooltipContent(tip);
  }
}

function renderRainRows() {
  const rows = element("rain-rows");
  rows.replaceChildren();
  const filter = element("area-filter").value;
  const [wet, heavy] = thresholds();
  const query = simplifyName(element("area-search").value);
  const matches = state.areas.filter((area) => {
    if (query && !simplifyName(area.name).includes(query)) return false;
    const summary = state.forecastAreas.get(area.code);
    return filter === "all" || (filter === "rain" && summary.rainy > 0) ||
      (filter === "heavy" && summary.value !== null && summary.value >= heavy) ||
      (filter === "data" && summary.valid > 0) || (filter === "missing" && !summary.valid);
  }).sort((a, b) => (state.forecastAreas.get(b.code).value ?? -1) -
    (state.forecastAreas.get(a.code).value ?? -1) || areaCollator.compare(a.name, b.name));
  for (const area of matches) {
    const summary = state.forecastAreas.get(area.code);
    const row = add(rows, "tr");
    const name = add(add(row, "td"), "button", area.name, "rain-place");
    name.type = "button";
    name.dataset.area = area.code;
    name.addEventListener("click", () => pickArea(area.code));
    const value = add(row, "td");
    if (summary.valid) {
      add(value, "i", undefined, "rain-sample-dot").style.setProperty("--rain", binFor(summary.value, state.listLayer).color);
    }
    add(value, "span", formatAmount(summary.value));
    add(row, "td", summary.valid + "/" + (summary.expected ?? area.stationIds.length));
  }
  const message = element("rain-empty");
  message.hidden = matches.length > 0;
  message.textContent = currentWindow().mode === "missing" ? "Chưa có số mưa cho kỳ này."
    : query ? "Không tìm thấy khu vực trong bộ lọc này."
    : filter === "rain" ? (observed() ? "Kỳ này chưa ghi nhận mưa từ " : "Kỳ này chưa có trạm nào được dự báo từ ") + formatAmount(wet) + " mm."
      : "Không có khu vực phù hợp với bộ lọc.";
}

function renderAreaDetail() {
  const area = state.areaByCode.get(state.areaCode);
  element("rain-list-view").hidden = Boolean(area);
  element("area-detail").hidden = !area;
  if (!area) return;

  element("area-title").textContent = area.name;
  const description = element("area-description");
  const stations = element("area-stations");
  description.replaceChildren();
  stations.replaceChildren();
  const summary = state.forecastAreas.get(area.code);
  if (summary.valid) {
    add(description, "p", layerLabel(state.listLayer) + " · cao nhất trong " + summary.valid + " trạm có số", "area-detail-label");
    add(add(description, "div", formatAmount(summary.value), "area-amount"), "small", periodUnit());
    if (publication) {
      add(description, "p", summary.valid + "/" + summary.expected +
        (observed() ? " trạm có số đo." : " trạm có dự báo."));
      return;
    }
    add(description, "p", summary.rainy + "/" + summary.valid + (observed() ? " trạm ghi nhận từ " : " trạm dự kiến từ ") +
      formatAmount(thresholds()[0]) + " mm.");
    if (summary.valid > 1) add(description, "p",
      (observed() ? "Các trạm đo được từ " : "Các trạm dự báo từ ") + formatAmount(summary.minimum) + " đến " + formatAmount(summary.value) + " mm.");
    else add(description, "p", "Kỳ này chỉ có số từ một trạm.");
  } else {
    add(description, "p", (summary.expected ?? area.stationIds.length) ? "Chưa có số mưa tại trạm cho kỳ này."
      : "Khu vực chưa có trạm trong bộ dữ liệu.");
  }
  if (!summary.readings.length) return;
  add(stations, "p", "Chọn trạm để xem chi tiết");
  const list = add(stations, "ul", undefined, "area-station-list");
  for (const {id, value} of summary.readings) {
    const button = add(add(list, "li"), "button");
    button.type = "button";
    add(button, "span", namedStation(id));
    add(button, "strong", unitValue(value));
    button.addEventListener("click", () => showStation(id, true));
  }
}

function pickArea(code) {
  if (state.areaCode === code) {
    showAllAreas();
    return;
  }
  state.areaCode = code;
  showRain(true);
  renderAreaDetail();
  updateAreaPaths();
  const path = areaPaths.get(code);
  if (path) {
    if (narrow.matches) {
      map.panInside(path.getBounds().getCenter(), {paddingTopLeft: [26, 151], paddingBottomRight: [26, 300]});
    } else {
      map.fitBounds(path.getBounds(), {...mapPadding(), maxZoom: 11, animate: false});
    }
  }
  element("back-to-rain").focus({preventScroll: true});
  syncUrl();
}

function showAllAreas() {
  const previous = state.areaCode;
  state.areaCode = null;
  showRain(true);
  renderAreaDetail();
  updateAreaPaths();
  fitMap();
  element("rain-rows").querySelector(`[data-area="${previous}"]`)?.focus({preventScroll: true});
  syncUrl();
}

function renderAreaPanel() {
  const [wet, heavy] = thresholds();
  state.listLayer = observed() ? "vrain" : activeModel();
  const field = rainLayers[state.listLayer].field;
  element("rain-title").textContent = observed() ? "Nơi ghi nhận có mưa" : "Nơi dự kiến có mưa";
  element("rain-toggle-label").textContent = observed() ? "Mưa đã đo" : "Nơi có mưa";
  element("area-unit").textContent = periodUnit();
  element("area-heavy-filter").textContent = "Từ " + formatAmount(heavy) + " mm";
  element("area-note").textContent = "Bảng " + layerLabel(state.listLayer) + " · có mưa từ " +
    formatAmount(wet) + " " + periodUnit() + " tại ít nhất một trạm.";
  state.forecastAreas = new Map(state.areas.map((area) => [
    area.code, publication ? publishedArea(area.code, wet)
      : summarizeArea(area, state.points, (p) => measurement(p, field), false, wet),
  ]));
  const sources = [...state.forecastAreas.values()];
  const withData = sources.filter((item) => item.valid > 0).length;
  const withRain = sources.filter((item) => item.rainy > 0).length;
  element("rain-count").textContent = withRain;
  const summary = element("rain-overview");
  summary.replaceChildren();
  add(summary, "strong", withRain + " khu vực có tín hiệu mưa");
  add(summary, "span", " · " + withData + "/" + state.areas.length + " khu vực có số");
  element("area-coverage").textContent = withData + "/" + state.areas.length +
    " khu vực có số theo " + layerLabel(state.listLayer) + "." +
    (state.unmatched.length ? " Có " + state.unmatched.length + " trạm chưa ghép được ranh giới." : "");
  renderRainRows();
  renderAreaDetail();
}

function publishedLayer() {
  return ["m5", "gfs"].includes(state.mapLayer) ? currentWindow().comparison : currentWindow();
}

function publishedArea(code, wet) {
  const row = publishedLayer().areaRows?.get(code);
  const value = row?.rainfall_mm ?? null;
  const expected = row?.expected ?? state.data.publication.slots[0].window.areaRows.get(code)?.expected ?? 0;
  return {value, valid: row?.available ?? 0, expected,
          rainy: Number(value !== null && value >= wet), readings: []};
}

function highlightList() {
  const signed = state.mapLayer === "difference";
  const suffix = state.mapLayer === "probability" ? "%" : " mm";
  const list = element("scan-stations");
  list.replaceChildren();
  element("scan-title").textContent = signed ? "Sai lệch lớn nhất" : "Giá trị cao nhất";
  const ranked = Array.from(state.points.values(), (point) => [point.station_id, mapValue(point)])
    .filter(([, value]) => value !== null)
    .sort(([, first], [, second]) => Math.abs(second) - Math.abs(first));
  if (!ranked.length) add(list, "li", "Chưa có số cho lớp này.", "source-caption");
  for (const [id, value] of ranked.slice(0, 3)) {
    const button = add(add(list, "li"), "button", undefined, "scan-point");
    button.type = "button";
    add(button, "span", namedStation(id));
    add(button, "strong", unitValue(value, suffix, signed));
    button.addEventListener("click", () => showStation(id, true));
  }
}

function renderMapLayer() {
  const byArea = state.view === "area";
  const window = currentWindow();
  const available = publication ? window.stations_with_measurement ?? publishedLayer().stations_with_forecast ?? 0
    : state.activeStations.filter(({station_id}) => mapValue(state.points.get(station_id)) !== null).length;
  const expected = publication ? window.scope ?? state.data.publication.slots[0].window.scope : state.activeStations.length;
  const count = available + "/" + expected + " trạm có số";
  element("coverage").textContent = count;
  for (const button of layerButtons) {
    button.hidden = !layerAllowed(button.dataset.layer);
    if (button.dataset.layer === "lightgbm") button.textContent = layerLabel("lightgbm");
    if (button.dataset.layer === "difference") button.textContent = "Sai lệch " + layerLabel(modelLayers()[0]) + " − Vrain";
    button.setAttribute("aria-pressed", String(button.dataset.layer === state.mapLayer));
  }
  for (const button of viewButtons) {
    button.setAttribute("aria-pressed", String(button.dataset.view === state.view));
    button.disabled = button.dataset.view === "area" && state.areas.length === 0;
  }
  element("station-scan").hidden = byArea;
  element("station-lookup").hidden = byArea;
  const areaStatus = element("area-coverage");
  areaStatus.hidden = !byArea && state.areas.length > 0;
  if (!state.areas.length) areaStatus.textContent = "Chưa có ranh giới khu vực. Bạn có thể xem theo trạm.";
  element("rain-toggle").hidden = state.areas.length === 0;
  makeLegend();
  if (state.areas.length) renderAreaPanel();
  if (byArea) {
    layer?.clearLayers();
    markers = new Map();
    state.displayAreas = state.mapLayer === state.listLayer ? state.forecastAreas
      : new Map(state.areas.map((area) => [
        area.code, summarizeArea(area, state.points, mapValue, state.mapLayer === "difference"),
      ]));
    if (areaLayer) {
      areaLayer.addTo(map);
      updateAreaPaths();
    }
  } else {
    if (areaLayer) areaLayer.remove();
    highlightList();
    renderPoints();
    highlightStation();
  }
}

function renderIssueStatus() {
  const window = currentWindow();
  const selected = state.selectedIssue;
  const savedAt = state.mapLayer === "m5" ? window.m5_recorded_utc ?? window.comparison?.recorded_utc : window.recorded_utc;
  const originalLead = window.source_lead ?? window.lead;
  const originalPeriod = (window.hours === 1 ? "Giờ " : "Ngày ") + originalLead.slice(1);
  const label = observed() ? "Lượng mưa thực đo Vrain của kỳ đang xem." :
    window.mode === "missing" ? "Chưa có dữ liệu cho kỳ đã chọn." :
    window.mode === "supplemental" ? "Tính bù lúc " + localTime(window.recorded_utc) +
      " theo mốc " + localTime(selected.issue_utc) + " (VN)." :
    state.activeSlot.fallback ? "Dùng " + originalPeriod + " của lượt " + localTime(selected.issue_utc) +
      " (VN)." + (savedAt ? " Ghi lúc " + localTime(savedAt) + " (VN)." : "") :
    savedAt ? "Mốc dữ liệu " + localTime(selected.issue_utc) +
      " · Ghi lúc " + localTime(savedAt) + " (VN)." :
    hourly() ? "Phát lại từ 24 giờ mưa Vrain." :
      selected.gfs_init_utc ? "GFS khởi tạo lúc " + localTime(selected.gfs_init_utc) + " (VN)." : "Dự báo lượng mưa ngày.";
  const saved = publication ? "Bản lưu " + localTime(state.data.publication.captured_utc) + " (VN). " : "";
  element("issue-meta").textContent = saved + label;
}

function render() {
  setTimeline();
  const window = currentWindow();
  updateScope();
  const active = new Set(state.activeStations.map(({station_id}) => station_id));
  state.points = new Map(window.points.filter(({station_id}) => active.has(station_id))
    .map((point) => [point.station_id, point]));
  if (!layerAllowed(state.mapLayer)) {
    state.mapLayer = modelLayers()[0];
    state.autoModel = true;
  }
  issueControl.value = state.selectedIssue.id;
  renderIssueStatus();
  const periodStatus = window.mode === "supplemental" ? "Tính bù từ " + localTime(state.selectedIssue.issue_utc) :
    state.activeSlot.fallback ? "Dùng lượt " + localTime(state.selectedIssue.issue_utc) :
    (["observed", "historical_replay", "supplemental", "missing"].includes(window.mode) ? windowLabel(window) : "");
  element("rain-period").textContent = activePeriodName() + " · " + validity(window)
    + (periodStatus ? " · " + periodStatus : "");
  const csv = element("export-forecast");
  csv.hidden = !state.member || !state.activeSlot.issue || window.mode === "missing";
  csv.href = "/api/export-forecast.csv?" + new URLSearchParams({
    issue: state.selectedIssue.id, lead: window.lead, scope: scopeControl.value,
  });
  renderTimeline();
  renderMapLayer();
  if (state.stationId) renderStation();
  syncUrl();
}

async function loadForecasts() {
  if (publication) return publication.forecasts();
  const data = await window.PBL6Portal.api("/api/forecast");
  if (data.schema_version !== 1 || data.product !== "station_forecast" ||
      !data.snapshots.length || !data.snapshots.every(({windows}) => windows.length === 9)) {
    throw new Error("Unexpected forecast format");
  }
  return data;
}

function applyViewer() {
  element("monitor-link").hidden = !state.member;
  if (!state.member) {
    element("account-link").hidden = false;
    element("account-name").hidden = true;
    element("sign-out").hidden = true;
  }
}

function fillIssues() {
  issueControl.replaceChildren();
  option(issueControl, "", publication ? "Tất cả kỳ trong bản lưu" : "Chọn một lượt đã lưu");
  for (const issue of state.data.snapshots) {
    const label = windowLabel(issue);
    option(issueControl, issue.id, localTime(issue.issue_utc) + " · " + label);
  }
}

async function refreshForecasts() {
  if (refreshing || document.hidden || !state) return;
  refreshing = true;
  try {
    const data = await loadForecasts().catch(() => state.data);
    if (JSON.stringify(data) === JSON.stringify(state.data)) {
      render();
      return;
    }
    if (state.boundaries && JSON.stringify(data.stations) !== JSON.stringify(state.data.stations)) {
      state.geometry = prepareAreas(state.boundaries, data.stations);
      state.scopeSignature = null;
    }
    state.data = data;
    if (publication) state.rainHistory = data.publication.observedDays;
    state.stationById = new Map(data.stations.map((station) => [station.station_id, station]));
    state.member = data.viewer === "member";
    if (state.timeView === "issue") {
      state.pinnedIssue = data.snapshots.find(({id}) => id === state.pinnedIssue.id)
        ?? data.snapshots.find(({issue_utc}) => issue_utc === state.pinnedIssue.issue_utc);
      if (!state.pinnedIssue) state.timeView = "future";
    }
    applyViewer();
    fillIssues();
    render();
  } catch {
    // Keep the last accessible snapshot during a transient request failure.
  } finally {
    refreshing = false;
    if (state.timeView !== "issue" && (state.rainHistoryFeed !== state.data ||
        state.rainHistoryHour !== Math.floor(Date.now() / 3600000))) loadRainHistory();
  }
}

async function start() {
  try {
    const api = publication?.read ?? window.PBL6Portal.api;
    const [data, boundaries, outline] = await Promise.all([
      loadForecasts(),
      api(publication ? "/wards.json" : "/api/areas")
        .then((value) => value.type === "FeatureCollection" ? value : null)
        .catch(() => null),
      api(publication ? "/outline.json" : "/api/area-outline")
        .then((value) => ["Polygon", "MultiPolygon"].includes(value.type) ? value : null)
        .catch(() => null),
    ]);
    const geometry = boundaries ? prepareAreas(boundaries, data.stations) : {shapes: [], unmatched: []};
    if (publication && geometry.shapes.length !== data.publication.total_areas) {
      throw new Error("Published forecast and ward boundaries do not match");
    }
    const query = new URLSearchParams(location.search);
    const pinned = data.snapshots.find(({id}) => id === query.get("issue"));
    const legacy = ["1", "2", "3"].includes(query.get("day")) ? "d" + query.get("day") : null;
    const lead = query.get("lead") ?? legacy ?? "h1";
    const futureKey = /^(h[136]|d[1-3])$/.test(lead) ? lead : "h1";
    const historyDay = query.get("rainDay");
    const historyHour = publication ? null : query.get("rainHour");
    const timeView = pinned ? "issue" : historyDay ? "past" : "future";
    const stationId = data.stations.find(({station_id}) => station_id === query.get("station"))?.station_id;
    const requestedLayer = layerButtons.find((button) => button.dataset.layer === query.get("layer"))?.dataset.layer;
    const view = publication || (geometry.shapes.length && !stationId && query.get("view") !== "station") ? "area" : "station";
    const areaCode = view === "area" && geometry.shapes.some(({code}) => code === query.get("area")) ? query.get("area") : null;
    const scope = !publication && (query.get("scope") === "all" || (stationId && !data.shared_stations.includes(stationId))) ? "all" : "common";
    state = {data, stationId, scope, mapLayer: requestedLayer, autoModel: !requestedLayer,
             member: data.viewer === "member", timeView, pinnedIssue: pinned, futureKey,
             slotKey: timeView === "past" ? historyDay : timeView === "future" && historyHour ? "p" + historyHour : futureKey,
             rainHistory: data.publication?.observedDays ?? [], rainHours: [], view, areaCode: null, boundaries, geometry, outline,
             extent: query.get("extent") === "full" ? "full" : "city",
             stationById: new Map(data.stations.map((station) => [station.station_id, station]))};
    if (publication) {
      state.areas = geometry.shapes;
      state.areaByCode = new Map(state.areas.map((area) => [area.code, area]));
      state.activeStations = [];
      state.unmatched = [];
      scopeControl.options[1].hidden = true;
      scopeControl.options[1].disabled = true;
      for (const button of viewButtons) button.hidden = button.dataset.view === "station";
    }
    applyViewer();
    fillIssues();
    setTimeline();
    updateScope();
    element("map-loading").hidden = true;
    element("workspace").hidden = false;
    showTools(!narrow.matches && view === "station");
    showRain(view === "area" && (!narrow.matches || Boolean(areaCode)));
    element("map-legend").open = !narrow.matches;
    initMap();
    render();
    if (stationId) showStation(stationId, true);
    if (areaCode) pickArea(areaCode);
    issueControl.addEventListener("change", () => {
      if (publication && !issueControl.value) showFuture();
      else chooseIssue(state.data.snapshots.find((issue) => issue.id === issueControl.value));
    });
    scopeControl.addEventListener("change", () => {
      state.scope = scopeControl.value;
      render();
    });
    element("open-station").addEventListener("click", () => showStation(stationControl.value, true));
    element("tools-toggle").addEventListener("click", () => showTools(element("tools-panel").hidden, true));
    element("close-tools").addEventListener("click", () => showTools(false, true));
    for (const button of viewButtons) {
      button.addEventListener("click", () => changeView(button.dataset.view));
    }
    element("rain-toggle").addEventListener("click", () => {
      const open = element("rain-panel").hidden;
      if (open && state.view !== "area") changeView("area");
      showRain(open, true);
    });
    element("close-rain").addEventListener("click", () => showRain(false, true));
    element("back-to-rain").addEventListener("click", showAllAreas);
    element("area-search").addEventListener("input", renderRainRows);
    element("area-filter").addEventListener("change", renderRainRows);
    const closeStation = () => {
      element("station-panel").hidden = true;
      markers.get(state.stationId)?.getElement()?.focus({preventScroll: true});
      syncUrl();
    };
    element("close-station").addEventListener("click", closeStation);
    document.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      if (!element("timeline-panel").hidden) showTimeline(false, true);
      else if (!element("station-panel").hidden) closeStation();
      else if (!element("tools-panel").hidden) showTools(false, true);
      else if (!element("rain-panel").hidden) showRain(false, true);
    });
    const timelineButton = element("timeline-toggle");
    timelineButton.addEventListener("click", () => showTimeline(element("timeline-panel").hidden, true));
    element("close-timeline").addEventListener("click", () => showTimeline(false, true));
    document.addEventListener("pointermove", (event) => {
      timelineButton.classList.toggle("near-edge", event.clientY >= window.innerHeight - 90);
    }, {passive: true});
    document.documentElement.addEventListener("pointerleave", () => timelineButton.classList.remove("near-edge"));
    bindTimeline();
    if (timeView !== "issue") loadRainHistory();
    for (const button of layerButtons) {
      button.addEventListener("click", () => {
        state.mapLayer = button.dataset.layer;
        state.autoModel = false;
        render();
      });
    }
    if (!narrow.matches && !stationId && timeView !== "past") showTimeline(true);
    window.setInterval(refreshForecasts, 60000);
    document.addEventListener("visibilitychange", refreshForecasts);
  } catch (error) {
    element("map-loading").hidden = true;
    element("workspace").hidden = true;
    const message = element("load-error");
    message.textContent = "Chưa mở được dữ liệu dự báo. Hãy tải lại trang.";
    message.hidden = false;
    console.error(error);
  }
}

start();
