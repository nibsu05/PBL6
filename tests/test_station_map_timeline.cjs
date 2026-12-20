"use strict";

const {deepStrictEqual, strictEqual} = require("node:assert");
const {test} = require("node:test");
global.window = {};
require("../demo/station_map/timeline.js");
const {todayHours, upcoming, history} = window.PBL6Timeline;
const HOUR = 3600000;
const iso = (ms) => new Date(ms).toISOString();

function issue(issue_utc, mode, hours = 24) {
  const origin = Date.parse(issue_utc);
  const duration = hours * HOUR;
  return {issue_utc, windows: Array.from({length: hours === 1 ? 6 : 3}, (_, i) => ({
    mode, hours, horizon: i + 1, start_utc: iso(origin + i * duration), end_utc: iso(origin + (i + 1) * duration),
  }))};
}

test("the daily forecast carries the period ending today until 19:00", () => {
  const before = Date.parse("2026-11-25T11:35:00Z");
  const replay = issue("2026-11-12T12:00:00Z", "historical_replay");
  const previous = issue("2026-11-24T12:00:00Z", "prospective");
  const days = upcoming([replay, previous], before).slice(6);
  deepStrictEqual(days.map(({fallback}) => fallback), [true, true, true]);
  deepStrictEqual(days.map(({window}) => window.end_utc.slice(0, 10)), ["2026-11-25", "2026-11-26", "2026-11-27"]);
  const missed = upcoming([previous], before + HOUR).slice(6);
  deepStrictEqual(missed.map(({available}) => available), [true, true, false]);
  deepStrictEqual(missed.map(({window}) => window.horizon), [2, 3, 3]);
  deepStrictEqual(upcoming([replay], before).slice(6).map(({available}) => available), [false, false, false]);
  const today = issue("2026-11-25T12:00:00Z", "prospective");
  const fresh = upcoming([previous, today, replay], before + HOUR).slice(6);
  strictEqual(fresh.every(({issue: source}) => source === today), true);
});

test("late computation fills 26–27 and yields to a scheduled forecast", () => {
  const recovery = issue("2026-11-24T12:00:00Z", "supplemental");
  for (const window of recovery.windows) window.recorded_utc = "2026-11-24T23:35:08Z";
  const morning = Date.parse("2026-11-25T00:00:00Z");
  const days = upcoming([recovery], morning).slice(6);
  deepStrictEqual(days.map(({window}) => window.mode), ["supplemental", "supplemental", "missing"]);
  const daily = issue("2026-11-25T12:00:00Z", "prospective");
  const evening = Date.parse("2026-11-25T12:05:00Z");
  strictEqual(upcoming([recovery,daily], evening).slice(6).every(({issue: source}) => source === daily), true);
});

test("hourly slots use exact upcoming hours and the newest actual forecast", () => {
  const now = Date.parse("2026-11-25T00:35:00Z");
  const previous = issue("2026-11-24T23:00:00Z", "prospective", 1);
  const current = issue("2026-11-25T00:00:00Z", "prospective", 1);
  const slots = upcoming([previous, current], now).slice(0, 6);
  strictEqual(slots.every(({issue: source}) => source === current), true);
  strictEqual(slots[0].window.start_utc, "2026-11-25T00:00:00.000Z");
  strictEqual(slots[5].window.end_utc, "2026-11-25T06:00:00.000Z");
  deepStrictEqual(upcoming([previous], now).slice(0, 6).map(({available}) => available),
    [true, true, true, true, true, false]);
  const carried = upcoming([previous], now)[0];
  strictEqual(carried.fallback, true);
  strictEqual(carried.window.horizon, 2);
  strictEqual(carried.window.start_utc, slots[0].window.start_utc);
});

test("the current M5 and R pair takes precedence over an older hourly lead only for its exact slot", () => {
  const now = Date.parse("2026-11-25T03:35:00Z");
  const older = issue("2026-11-25T00:00:00Z", "prospective", 1);
  const current = issue("2026-11-25T03:00:00Z", "supplemental", 1);
  for (const w of current.windows) w.recorded_utc = "2026-11-25T03:20:00Z";
  const third = current.windows[2];
  third.lead = "h3";
  third.m5_recorded_utc = "2026-11-25T03:22:00Z";
  const slots = upcoming([older, current], now);
  strictEqual(slots[0].issue, older);
  strictEqual(slots[1].issue, older);
  strictEqual(slots[2].issue, current);
  strictEqual(upcoming([older, current], now + HOUR)[1].issue, older);
});

test("seven past days exclude the current day and prefer Vrain totals", () => {
  const now = Date.parse("2026-11-24T23:35:00Z");
  const saved = issue("2026-11-23T12:00:00Z", "prospective");
  const day = {start_utc: "2026-11-23T12:00:00Z", end_utc: "2026-11-24T12:00:00Z",
    points: [{station_id: "A", observed_mm: 0}]};
  const slots = history([saved], [day], now);
  strictEqual(slots.length, 7);
  strictEqual(slots[0].key, "2026-11-18");
  strictEqual(slots[6].key, "2026-11-24");
  strictEqual(slots[6].window.mode, "observed");
  strictEqual(slots[6].window.points[0].observed_mm, 0);
});

test("the timeline includes completed hours since Vietnam midnight", () => {
  const now = Date.parse("2026-11-24T23:20:00Z");
  const saved = issue("2026-11-24T17:00:00Z", "prospective", 1);
  const reading = {start_utc: "2026-11-24T21:00:00Z", end_utc: "2026-11-24T22:00:00Z",
    points: [{station_id: "A", observed_mm: 1.2}]};
  const earlier = todayHours([saved], [reading], now);
  strictEqual(earlier.length, 6);
  strictEqual(earlier[0].window.start_utc, "2026-11-24T17:00:00.000Z");
  strictEqual(earlier[4].window.mode, "observed");
  strictEqual(earlier[5].window.mode, "prospective");
});
