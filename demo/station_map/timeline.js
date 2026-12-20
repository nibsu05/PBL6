"use strict";

window.PBL6Timeline = (() => {
  const HOUR = 3600000;
  const DAY = 24 * HOUR;

  function vietnamDay(value) {
    return new Date(new Date(value).getTime() + 7 * HOUR).toISOString().slice(0, 10);
  }

  function slot(key, hours, start, end, windows, horizon, currentIssue = null) {
    const record = windows.get(end);
    const window = record?.window ?? {lead: (hours === 1 ? "h" : "d") + horizon, horizon, hours,
      start_utc: new Date(start).toISOString(), end_utc: new Date(end).toISOString(), mode: "missing", points: []};
    const fallback = Boolean(currentIssue !== null && record && Date.parse(record.issue.issue_utc) < currentIssue);
    return {key, hours, window, issue: record?.issue ?? null, available: window.mode !== "missing", fallback};
  }

  function indexedWindows(snapshots, now, future) {
    const result = {1: new Map(), 24: new Map()};
    for (const issue of snapshots) {
      const issued = Date.parse(issue.issue_utc);
      if (issued > now) continue;
      for (const window of issue.windows) {
        const end = Date.parse(window.end_utc);
        let priority = {prospective: 2, supplemental: 1, historical_replay: 0}[window.mode];
        const allowed = future ? priority > 0 && end > now : priority >= 0 && end <= now;
        if (!allowed) continue;
        if (window.recorded_utc && Date.parse(window.recorded_utc) > now) continue;
        if (window.mode === "supplemental") {
          const computed = Date.parse(window.recorded_utc);
          if (!(issued < computed && computed <= now && computed < Date.parse(window.start_utc))) continue;
        }
        if (future && window.hours === 1 && issued === Math.floor(now / HOUR) * HOUR &&
            window.m5_recorded_utc && ["h3", "h6"].includes(window.lead)) priority += 1;
        const key = result[window.hours];
        const prior = key.get(end);
        if (!prior || priority > prior.priority || (priority === prior.priority && issued > prior.issued)) {
          key.set(end, {issue, window, priority, issued});
        }
      }
    }
    return result;
  }

  function upcoming(snapshots, now) {
    const rows = indexedWindows(snapshots, now, true);
    const currentHour = Math.floor(now / HOUR) * HOUR;
    const todayAt19 = Date.parse(vietnamDay(now) + "T12:00:00Z");
    const dailyStart = now < todayAt19 && rows[24].has(todayAt19) ? todayAt19 - DAY : todayAt19;
    const hours = Array.from({length: 6}, (_, i) => slot("h" + (i + 1), 1,
      currentHour + i * HOUR, currentHour + (i + 1) * HOUR, rows[1], i + 1, currentHour));
    const days = Array.from({length: 3}, (_, i) => slot("d" + (i + 1), 24,
      dailyStart + i * DAY, dailyStart + (i + 1) * DAY, rows[24], i + 1, todayAt19));
    return hours.concat(days);
  }

  function pastWindows(snapshots, observations, now, hours) {
    const rows = indexedWindows(snapshots, now, false)[hours];
    for (const measured of observations) {
      const end = Date.parse(measured.end_utc);
      if (end > now || (!measured.points.length && !measured.areaRows?.size)) continue;
      const window = {...measured, lead: hours === 1 ? "h1" : "d1", horizon: 1, hours, mode: "observed"};
      rows.set(end, {issue: null, window});
    }
    return rows;
  }

  function todayHours(snapshots, observations, now) {
    const rows = pastWindows(snapshots, observations, now, 1);
    const midnight = Date.parse(vietnamDay(now) + "T00:00:00+07:00");
    const elapsed = Math.floor((now - midnight) / HOUR);
    return Array.from({length: elapsed}, (_, i) => {
      const end = midnight + (i + 1) * HOUR;
      return slot("p" + end, 1, end - HOUR, end, rows, 1);
    });
  }

  function history(snapshots, observations, now) {
    const rows = pastWindows(snapshots, observations, now, 24);
    const todayAt19 = Date.parse(vietnamDay(now) + "T12:00:00Z");
    return Array.from({length: 7}, (_, i) => {
      const end = todayAt19 - (7 - i) * DAY;
      return slot(vietnamDay(end), 24, end - DAY, end, rows, 1);
    });
  }

  function singleIssue(issue) {
    return issue.windows.map((window) => ({key: window.lead, hours: window.hours, window, issue,
      available: window.mode !== "missing"}));
  }

  return {vietnamDay, todayHours, upcoming, history, singleIssue};
})();
