"use strict";

window.PBL6PublishedForecast = (() => {
  async function read(path) {
    const response = await fetch(path, {cache: "no-store"});
    if (!response.ok) throw new Error("Cannot read the published forecast asset: " + path);
    return response.json();
  }

  function wardWindow(period) {
    return {...period, points: [], areaRows: new Map(period.rows.map((row) => [row.code, row]))};
  }

  function forecastWindow(period) {
    const window = {...wardWindow(period), lead: period.key, horizon: Number(period.key.slice(1))};
    if (period.alternative?.model === (period.hours === 1 ? "M5-Vrain" : "GFS")) {
      window.comparison = wardWindow(period.alternative);
    }
    return window;
  }

  async function forecasts() {
    const snapshot = await read("/pbl6-forecast.json");
    if (snapshot.schema_version !== 1 || snapshot.product !== "pbl6_ward_forecast" ||
        !Number.isFinite(Date.parse(snapshot.captured_utc)) || !Array.isArray(snapshot.periods) ||
        snapshot.periods.map(({key}) => key).join(",") !== "h1,h2,h3,h4,h5,h6,d1,d2,d3") {
      throw new Error("Unexpected published forecast format");
    }
    const issues = new Map();
    const now = Math.max(Date.now(), Date.parse(snapshot.captured_utc));
    const slots = snapshot.periods.filter(({key}) => !["h2", "h4", "h5"].includes(key)).map((period) => {
      const {key, hours, mode} = period;
      const window = forecastWindow(period);
      const available = (mode === "prospective" || mode === "supplemental") && Date.parse(window.end_utc) > now;
      let issue = null;
      if (available) {
        const id = ["saved", mode, Date.parse(period.issue_utc)].join("-");
        if (!issues.has(id)) {
          issues.set(id, {id, mode, issue_utc: period.issue_utc, windows: []});
        }
        issue = issues.get(id);
        issue.windows.push(window);
      }
      if (!available) {
        window.mode = "missing";
        window.areaRows.clear();
        delete window.comparison;
      }
      return {key, hours, available, window, issue, fallback: available && period.fallback === true};
    });
    if (snapshot.latest_m5?.windows.length) {
      issues.set("m5-latest", {id: "m5-latest", mode: "prospective", label: "Lượt M5 đã lưu",
        issue_utc: snapshot.latest_m5.issue_utc, windows: snapshot.latest_m5.windows.map(forecastWindow)});
    }
    if (!issues.size && !snapshot.observed_days?.length) throw new Error("No public rainfall data");
    return {
      viewer: "guest",
      stations: [],
      shared_stations: [],
      snapshots: [...issues.values()],
      publication: {
        captured_utc: snapshot.captured_utc, total_areas: snapshot.total_areas, slots,
        observedDays: (snapshot.observed_days ?? []).map(wardWindow),
      },
    };
  }

  return {read, forecasts};
})();
