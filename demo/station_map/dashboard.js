"use strict";

(() => {
  const tabs = [...document.querySelectorAll(".dashboard-tabs [role=tab]")];
  const compactMenu = window.matchMedia("(max-width: 720px)");
  const setMenuOrientation = () => tabs[0].parentElement.setAttribute(
    "aria-orientation", compactMenu.matches ? "horizontal" : "vertical");
  setMenuOrientation();
  compactMenu.addEventListener("change", setMenuOrientation);
  function openPanel(id) {
    const active = tabs.find((tab) => tab.getAttribute("aria-controls") === id) ?? tabs[0];
    for (const tab of tabs) {
      const selected = tab === active;
      tab.setAttribute("aria-selected", String(selected));
      tab.tabIndex = selected ? 0 : -1;
      document.getElementById(tab.getAttribute("aria-controls")).hidden = !selected;
    }
    return active;
  }
  const syncTab = () => openPanel(location.hash.slice(1) === "admin-inbox" ? "su-co" : location.hash.slice(1));
  syncTab();
  window.addEventListener("hashchange", syncTab);
  for (const [index, tab] of tabs.entries()) {
    const select = (next) => {
      const id = next.getAttribute("aria-controls");
      history.replaceState(null, "", "#" + id);
      openPanel(id).focus({preventScroll: true});
    };
    tab.addEventListener("click", () => select(tab));
    tab.addEventListener("keydown", (event) => {
      const {key} = event;
      if (!["ArrowLeft", "ArrowRight", "ArrowUp", "ArrowDown", "Home", "End"].includes(key)) return;
      event.preventDefault();
      const next = key === "Home" ? 0 : key === "End" ? tabs.length - 1 :
        (index + (["ArrowRight", "ArrowDown"].includes(key) ? 1 : -1) + tabs.length) % tabs.length;
      select(tabs[next]);
    });
  }
  const {api, send} = window.PBL6Portal;
  const get = (id) => document.getElementById(id);
  const dayButtons = [...document.querySelectorAll("[data-check-day]")];
  const number = new Intl.NumberFormat("vi-VN", {minimumFractionDigits: 2, maximumFractionDigits: 2});
  const percent = new Intl.NumberFormat("vi-VN", {style: "percent", maximumFractionDigits: 0});
  const clock = new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hour12: false,
  });
  const hours = new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });
  const dates = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit",
  });
  const modelStyles = {
    B: {name: "LightGBM B", color: "var(--series-lightgbm)"},
    GFS: {name: "GFS", color: "var(--series-gfs)"},
    MOS_LONG: {name: "MOS", color: "#ab763e"},
  };
  let verification;
  let day = 1;
  let checking = false;
  let updatingResults = false;
  let inboxSignature;
  let checkingInbox = false;
  let writingInbox = false;
  let selectedRun;
  const ledgers = {hourly: [], daily: []};
  let pollAfterProbe;
  let checkingUpdate = false;
  let startingUpdate = false;
  let updateActive = false;
  let updateSignature;
  const query = new URLSearchParams(location.search);
  if ([1, 2, 3].includes(Number(query.get("day")))) day = Number(query.get("day"));

  function add(parent, tag, value, className) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (value !== undefined) node.textContent = value;
    parent.append(node);
    return node;
  }

  function time(value) {
    return value ? clock.format(new Date(value)) : "Chưa có";
  }

  function notify(message, id = "dashboard-error") {
    get(id).textContent = message;
    get(id).hidden = !message;
  }

  const runLabels = {recorded: "Đã phát", missed: "Vắng lượt", blocked: "Thiếu nguồn", failed: "Lỗi",
    skipped: "Quá hạn", pending: "Đang chờ", unscheduled: "Chưa đặt lịch", running: "Đang chạy",
    interrupted: "Gián đoạn"};
  const runReasons = {
    incomplete_24h_history: "Thiếu chuỗi mưa 24 giờ liên tục",
    vrain_session: "Phiên Vrain cần làm mới",
    late_source: "Số đo về sau hạn lưu dự báo",
    outside_hourly_window: "Tác vụ bắt đầu sau hạn lưu",
    hourly_source_or_inference_error: "Thu dữ liệu hoặc tính dự báo gặp lỗi",
    hourly_job_error: "Lượt chạy giờ gặp lỗi",
    vrain_unavailable: "Vrain chưa trả dữ liệu dùng được",
    vrain_18h_pending: "Chưa có đủ mưa trạm tới 18:00",
    gfs_unavailable: "Chưa đủ trường GFS",
    outside_forecast_window: "Tác vụ chạy ngoài khung thu đầu vào",
    issue_record_error: "Thu đầu vào hoặc lưu dự báo gặp lỗi",
    job_timeout: "Tác vụ đã quá thời gian",
    job_error: "Lượt chạy gặp lỗi",
  };

  function renderAdminAlerts(data) {
    const signature = JSON.stringify(data);
    if (signature === inboxSignature) return;
    inboxSignature = signature;
    for (const id of ["admin-unread", "overview-unread"]) {
      const label = get(id);
      label.hidden = !data.unread;
      label.textContent = data.unread + " chưa đọc";
    }
    get("alerts-read-all").hidden = !data.unread;
    get("alerts-delete-read").hidden = !data.has_read;
    const list = get("alert-items");
    list.replaceChildren();
    for (const item of data.items) {
      const card = add(list, "article", undefined, "card admin-alert");
      card.dataset.unread = String(!item.read_utc);
      const heading = add(card, "div");
      add(heading, "h3", item.title);
      const when = add(heading, "time", time(item.last_seen_utc) + " (VN)" +
        (item.occurrences > 1 ? " · " + item.occurrences + " lần ghi nhận" : ""));
      when.dateTime = item.last_seen_utc;
      const action = item.read_utc ? "Xóa" : "Đã đọc";
      const button = add(card, "button", action, "action");
      button.type = "button";
      button.setAttribute("aria-label", action + " · " + item.title);
      button.addEventListener("click", () => updateAlerts(item.read_utc ? "delete" : "read", {id: item.id}));
      const detail = item.detail.replace(/[a-z]+(?:_[a-z0-9]+)+/g, (code) => runReasons[code] || code);
      add(card, "p", detail);
      if (item.resolved_utc) {
        const recovered = add(card, "p", "Đã khôi phục · " + time(item.resolved_utc), "alert-recovered");
        recovered.dataset.status = "ok";
      }
      add(card, "p", item.action);
    }
    notify(data.items.length ? "" : "Chưa có thông báo.", "alerts-feedback");
  }

  async function refreshAdminAlerts() {
    if (checkingInbox || writingInbox) return;
    checkingInbox = true;
    try {
      const result = await api("/api/admin/alerts");
      if (!writingInbox) renderAdminAlerts(result);
    } catch (error) {
      if (error.status === 401) window.location.replace("/login");
      else notify("Chưa đọc được hộp thông báo. Trang sẽ thử lại.", "alerts-feedback");
    } finally {
      checkingInbox = false;
    }
  }

  async function updateAlerts(action, body) {
    if (writingInbox) return;
    writingInbox = true;
    try {
      renderAdminAlerts(await send("/api/admin/alerts/" + action, body));
    } catch (error) {
      if (error.status === 401) window.location.replace("/login");
      else notify("Chưa cập nhật được thông báo. Hãy thử lại.", "alerts-feedback");
    } finally {
      writingInbox = false;
    }
  }

  function sourceCard(container, title, status, label, facts) {
    const card = add(get(container), "article", undefined, "card source-card");
    const header = add(card, "div", undefined, "source-heading");
    add(header, "h3", title);
    const badge = add(header, "span", label, "status-badge");
    badge.dataset.status = status;
    addFacts(card, facts, "source-facts");
  }

  function addFacts(container, facts, className) {
    const list = add(container, "dl", undefined, className);
    for (const [name, value] of facts) {
      const fact = add(list, "div");
      add(fact, "dt", name);
      add(fact, "dd", value);
    }
  }

  function dayJob(job, fallback) {
    if (!job) return fallback;
    const labels = {
      running: "Đang chạy",
      recorded: "Đã lưu trước giờ phát",
      already_recorded: "Đã có bản lưu",
      verified: "Đã đối chiếu",
      pending: "Đang chờ đủ số đo",
      vrain_unavailable: "Dừng vì Vrain chưa trả dữ liệu",
      vrain_18h_pending: "Chờ mưa trạm đến 18:00",
      gfs_unavailable: "Chưa đủ trường GFS",
      outside_forecast_window: "Đã qua khung thu dữ liệu",
      no_due_issue: "Chưa có lượt đến hạn",
      issue_record_error: "Thu hoặc lưu dự báo gặp lỗi",
      job_error: "Lượt chạy gặp lỗi",
      job_timeout: "Lượt chạy đã quá thời gian",
    };
    return (labels[job.reason] ?? labels[job.status] ?? fallback) + " · " + time(job.finished_utc ?? job.started_utc);
  }

  function renderDaily(daily, forecast) {
    const schedule = daily?.schedule;
    const badge = get("schedule-state");
    const disabled = schedule?.task_state === "Disabled";
    badge.textContent = disabled ? "Đã tắt" : schedule ? "Đã đăng ký" : "Chưa đăng ký";
    badge.dataset.status = schedule && !disabled ? "ok" : "waiting";
    const latestProbe = daily?.probe?.finished_utc;
    const collection = daily?.forecast
      ? "Lượt thu gần nhất " + time(daily.forecast.started_utc)
      : latestProbe ? "Đã thử nguồn lúc " + time(latestProbe) : "Chưa chạy theo lịch";
    get("collection-step").textContent = collection;
    get("forecast-step").textContent = dayJob(daily?.forecast,
      forecast ? "Đã ghi " + time(forecast.issue_utc) : "Chưa có dự báo mới");
    get("truth-step").textContent = dayJob(daily?.verify, "Chờ lượt dự báo đầu tiên");
    get("schedule-note").textContent = schedule
      ? "Giờ Việt Nam. Tác vụ chạy khi máy còn bật và tài khoản Windows đang đăng nhập."
      : "Có thể kiểm tra nguồn thủ công. Web hiện đọc các bản dự báo đã lưu trên máy.";
    get("daily-schedule").hidden = false;
  }

  function channelText(channel) {
    if (!channel) return "Chưa kiểm tra";
    if (channel.status === "ok") return channel.stations + " trạm có số";
    if (channel.status === "waiting") return "Chờ số đo";
    return channel.http_status ? "HTTP " + channel.http_status : "Lấy dữ liệu lỗi";
  }

  function renderOverview(data) {
    get("operation-cards").replaceChildren();
    const {hourly, daily} = data;
    const {last_recorded: last, last_verified: truth} = hourly;
    const gap = hourly.gaps.at(-1);
    const hourDue = hourly.slots.filter((slot) => slot.due).at(-1);
    const hourMissed = hourDue && hourDue.status !== "recorded";
    const hourBadge = gap && !gap.recovered_utc ? ["error", "Gián đoạn"]
      : hourMissed ? ["waiting", runLabels[hourDue.status]]
      : gap ? ["ok", "Đã khôi phục"]
      : last ? (last.stations < last.stations_expected ? ["waiting", "Thiếu trạm"] : ["ok", "Đã phát"])
      : ["waiting", "Chờ lượt phát"];
    sourceCard("operation-cards", "Dự báo 1–6 giờ", ...hourBadge, [
      ["Mốc đã lưu gần nhất", last ? `${time(last.issue_utc)} · ${last.stations}/${last.stations_expected} trạm` : "Chưa ghi nhận"],
      ...(gap ? [["Gián đoạn gần nhất", `${gap.count} mốc · ${time(gap.first_issue_utc)} → ${time(gap.last_issue_utc)}`]] : []),
      ["Lượt chạy kế tiếp", time(hourly.next_run_utc)],
      ["Đối chiếu gần nhất", truth ? `${time(truth.issue_utc)} · ${truth.observed_cells} cặp` : "Chờ thực đo"],
    ]);

    const day = daily.slots.filter((slot) => !["pending", "running", "unscheduled"].includes(slot.status)).at(-1);
    const dayBadge = !day ? ["waiting", "Chờ lượt 19:00"]
      : day.status !== "recorded" ? ["error", runLabels[day.status]]
      : day.available < day.expected ? ["waiting", "Thiếu trạm"] : ["ok", "Đúng lịch"];
    const periods = daily.map_periods;
    const dayAvailability = [["prospective", "Đúng lịch"], ["supplemental", "Tính bù"], ["missing", "Chưa có"]]
      .map(([mode, label]) => {
        const ends = periods.filter((period) => period.mode === mode).map((period) => dates.format(new Date(period.end_utc)));
        return ends.length ? `${label} ${ends.join(", ")}` : "";
      }).filter(Boolean).join(" · ");
    sourceCard("operation-cards", "Dự báo 1–3 ngày", ...dayBadge, [
      ["Lượt theo lịch gần nhất", day ? `${time(day.issue_utc)} · ${runLabels[day.status]}` : "Chưa đến hạn"],
      ["Kỳ kết thúc trên bản đồ", dayAvailability],
      ["Lượt thu kế tiếp", time(daily.next_run_utc)],
    ]);

    const gfs = data.sources.gfs;
    const cycleMatches = gfs?.cycle && Date.parse(gfs.cycle) === Date.parse(daily.expected_gfs_cycle_utc);
    const needed = cycleMatches && gfs.status === "ok";
    const gfsStatus = needed ? ["ok", "GFS có trường cần"] : ["waiting", "Chờ chu kỳ GFS"];
    sourceCard("operation-cards", "Dữ liệu đầu vào", ...gfsStatus, [
      ["Mưa Vrain mới nhất", time(data.last_vrain_hour)],
      ["Mốc mưa cần cho lượt ngày", time(daily.expected_vrain_cutoff_utc)],
      ["Chu kỳ GFS cần cho lượt kế tiếp", time(daily.expected_gfs_cycle_utc) + " (VN)"],
      ["Chu kỳ GFS đã kiểm tra", gfs?.cycle ? `${time(gfs.cycle)} · ${gfs.fields ?? 0}/19 trường` : "Chưa ghi nhận"],
    ]);
  }

  function updatePressedSlot() {
    for (const button of document.querySelectorAll(".run-ledger button[data-issue]")) {
      button.setAttribute("aria-pressed", String(selectedRun?.branch === button.dataset.branch
        && selectedRun.issue === button.dataset.issue));
    }
  }

  function renderLedger(branch, slots) {
    ledgers[branch] = slots;
    get(branch + "-ledger").hidden = !slots.length;
    const due = slots.filter((slot) => slot.due);
    const onTime = due.filter(({status}) => status === "recorded").length;
    get(branch + "-ledger-summary").textContent = due.length
      ? `${onTime}/${due.length} mốc đã phát đúng hạn · Giờ Việt Nam`
      : "Chờ mốc đầu tiên đến hạn · Giờ Việt Nam";
    const cells = get(branch + "-ledger-slots");
    const signature = JSON.stringify(slots);
    if (cells.dataset.signature === signature) return;
    cells.dataset.signature = signature;
    cells.replaceChildren();
    for (const slot of slots) {
      const cell = add(cells, "li");
      const button = add(cell, "button");
      button.type = "button";
      button.dataset.branch = branch;
      button.dataset.issue = slot.issue_utc;
      button.dataset.status = slot.status === "recorded" && slot.available < slot.expected ? "partial" : slot.status;
      button.disabled = slot.status === "unscheduled" && !slot.supplemental;
      const format = branch === "hourly" ? hours : dates;
      add(button, "time", format.format(new Date(slot.issue_utc))).dateTime = slot.issue_utc;
      const label = slot.status === "recorded" ? `${slot.available}/${slot.expected} trạm` : runLabels[slot.status];
      const text = label + (slot.supplemental && slot.status !== "recorded" ? " · Có tính bù" : "");
      add(button, "span", text);
      button.setAttribute("aria-label", `${time(slot.issue_utc)} · ${text}`);
      button.addEventListener("click", () => {
        selectedRun = {branch, issue: slot.issue_utc};
        updatePressedSlot();
        renderRunDetail();
        get("run-detail-close").focus();
      });
    }
    updatePressedSlot();
  }

  async function renderRunDetail() {
    const panel = get("run-detail");
    const slot = selectedRun && ledgers[selectedRun.branch].find((item) => item.issue_utc === selectedRun.issue);
    panel.hidden = !slot;
    if (!slot) {
      delete panel.dataset.signature;
      return;
    }
    const branch = selectedRun.branch;
    const signature = branch + JSON.stringify(slot);
    if (panel.dataset.signature === signature) return;
    panel.dataset.signature = signature;
    const title = branch === "hourly" ? "Lượt 1–6 giờ" : "Lượt 1–3 ngày";
    get("run-detail-title").textContent = `${title} · ${time(slot.issue_utc)}`;
    const content = get("run-detail-facts");
    content.replaceChildren();
    const facts = [["Trạng thái", runLabels[slot.status]], ["Theo lịch", time(slot.run_at_utc)],
      ["Hạn lưu", time(slot.deadline_utc)], ["Bắt đầu", slot.started_utc ? time(slot.started_utc) : "Chưa có nhật ký"]];
    if (slot.finished_utc) facts.push(["Kết thúc", time(slot.finished_utc)]);
    if (slot.received_utc) facts.push(["Nhận dữ liệu Vrain", time(slot.received_utc)]);
    if (slot.recorded_utc) {
      facts.push(["Ghi dự báo", time(slot.recorded_utc)], ["Độ phủ", `${slot.available}/${slot.expected} trạm`],
                 ["Đối chiếu", slot.verified ? "Đã có thực đo" : "Chờ số đo đến " + time(slot.truth_due_utc)]);
    }
    if (slot.status !== "recorded") {
      const reason = runReasons[slot.reason] || (slot.status === "missed" ? (slot.started_utc
        ? "Chưa tìm thấy tệp dự báo hợp lệ sau lần chạy" : "Chưa có nhật ký tác vụ cho mốc này") : "");
      if (reason) facts.push(["Chi tiết", reason]);
    }
    const late = slot.supplemental;
    if (late) facts.push(["Bản tính bù", `${time(late.recorded_utc)} · ${late.available}/${slot.expected} trạm · Kết thúc ${late.end_times.map((end) => dates.format(new Date(end))).join(", ")}`]);
    addFacts(content, facts, "run-detail-grid");
    if (slot.id || late) {
      const link = add(content, "a", "Mở trên bản đồ", "action");
      link.href = "/?" + new URLSearchParams({issue: slot.id || late.id, lead: "d1"});
    }
    const coverage = slot.available ?? late?.available;
    if (!(coverage < slot.expected)) return;
    const pending = add(content, "p", "Đang đọc danh sách trạm thiếu…", "subtle");
    try {
      const params = new URLSearchParams({branch, at: slot.issue_utc});
      const result = await api("/api/admin/run-stations?" + params);
      if (panel.dataset.signature !== signature) return;
      pending.textContent = result.stations.length ? "Trạm thiếu và mốc đo gần nhất trong dữ liệu của lượt" : "Chưa đọc được danh sách trạm thiếu.";
      if (!result.stations.length) return;
      const list = add(content, "ul", undefined, "run-missing");
      for (const station of result.stations) {
        add(list, "li", `${station.name} (${station.id}) · ${station.last_hour ? time(station.last_hour) : "Chưa có số đo hợp lệ trong bản thu"}`);
      }
    } catch (error) {
      if (error.status === 401) window.location.replace("/login");
      if (panel.dataset.signature === signature) pending.textContent = "Chưa đọc được danh sách trạm thiếu.";
    }
  }

  function renderStatus(data) {
    const {gfs, vrain} = data.sources;
    const forecast = data.last_recorded_issue;
    renderOverview(data);
    renderLedger("hourly", data.hourly.slots);
    renderLedger("daily", data.daily.slots);
    renderRunDetail();
    renderDaily(data.daily, forecast);
    get("source-cards").replaceChildren();
    get("status-refresh").textContent = "Cập nhật " + time(data.checked_at) + " (VN)";
    sourceCard("source-cards", "GFS · Khí tượng dự báo", gfs?.status ?? "unknown",
               gfs?.status === "ok" ? (gfs.kind === "decode" ? "Đã tải và giải mã" : "Đủ chỉ mục") :
                 gfs?.status === "error" ? "Lấy dữ liệu lỗi" : "Chưa kiểm tra", [
      ["Lần kiểm tra gần nhất", time(gfs?.checked_at)],
      ["Chu kỳ GFS", time(gfs?.cycle)],
      ["Số trường ở lần kiểm tra", Number.isInteger(gfs?.fields) ? gfs.fields + " / 19" : "Chưa rõ"],
      ["Lần giải mã dữ liệu đầy đủ", data.last_gfs_decode
        ? time(data.last_gfs_decode.checked_at) + " · " + data.last_gfs_decode.stations + " trạm" : "Chưa ghi nhận"],
    ]);
    sourceCard("source-cards", "Vrain · Mưa tại trạm", vrain?.status ?? "unknown",
               vrain?.status === "ok" ? "Có số đo" : vrain?.status === "error"
                 ? (vrain.http_status ? "Lỗi HTTP " + vrain.http_status : "Lấy dữ liệu lỗi")
                 : vrain?.status === "waiting" ? "Chờ số đo" : "Chưa kiểm tra", [
      ["Lần kiểm tra gần nhất", time(vrain?.checked_at)],
      ...(vrain?.channels ? [["Kênh hiện tại", channelText(vrain.channels.modern)],
                            ["Kênh lịch sử", channelText(vrain.channels.legacy)]] : []),
      ...(vrain?.inventory_http_status ? [["Danh mục theo phiên hiện tại",
        vrain.authorized_group ? "HTTP 200 · Có nhóm Đà Nẵng" : "HTTP " + vrain.inventory_http_status]] : []),
      ["Ngày yêu cầu dữ liệu", vrain?.day ?? "Chưa rõ"],
      ["Số trạm có giá trị trả về", vrain?.stations ?? "Chưa rõ"],
      ["Giờ có số đo mới nhất trong lần kiểm tra", time(vrain?.last_hour)],
    ]);
    const button = get("source-check");
    button.disabled = data.source_probe_running;
    button.textContent = data.source_probe_running ? "Đang kiểm tra nguồn…" : "Kiểm tra nguồn";
  }

  async function refreshStatus() {
    if (checking) return;
    checking = true;
    try {
      const data = await api("/api/status");
      renderStatus(data);
      refreshAdminAlerts();
      notify("", "status-error");
      if (data.source_probe_running) {
        window.clearTimeout(pollAfterProbe);
        pollAfterProbe = window.setTimeout(refreshStatus, 1500);
      } else if (!get("probe-feedback").hidden &&
                 get("probe-feedback").textContent === "Đang hỏi GFS và Vrain…") {
        notify("Đã kiểm tra xong. Xem giờ và kết quả mới ở từng nguồn.", "probe-feedback");
      }
    } catch (error) {
      if (error.status === 401) window.location.replace("/login");
      else notify("Chưa đọc được trạng thái nguồn. Bảng sẽ thử lại.", "status-error");
    } finally {
      checking = false;
    }
  }

  function format(value) {
    return value === null ? "—" : number.format(value);
  }

  function renderErrors(window, issue) {
    const parent = get("issue-errors");
    parent.replaceChildren();
    if (!window.largest_errors.length) {
      add(parent, "p", "Chưa có cặp dự báo và thực đo hợp lệ.", "subtle");
      return;
    }
    for (const item of window.largest_errors) {
      const row = add(parent, "a", undefined, "issue-error");
      row.href = "/?" + new URLSearchParams({
        issue: issue.id, day: String(day), layer: "difference", station: item.station_id,
      });
      add(row, "strong", item.station_id);
      add(row, "span", format(item.predicted_mm) + " dự báo · " + format(item.observed_mm) + " thực đo", "subtle");
      const value = add(row, "strong", (item.error > 0 ? "+" : "") + format(item.error) + " mm", "issue-error-value");
      value.dataset.sign = item.error < 0 ? "under" : "over";
    }
  }

  function renderIssue() {
    const issue = verification.replay_issues.find(({id}) => id === get("check-issue").value);
    const window = issue.windows.find(({horizon}) => day === horizon);
    get("check-period").textContent = time(window.start_utc) + " → " + time(window.end_utc) + " (VN)";
    const stats = get("check-stats");
    stats.replaceChildren();
    for (const [value, label] of [
      [window.stations + " / " + verification.roster, "trạm đủ số để so"],
      [window.scores[0].over_20, "trạm có sai lệch LightGBM trên 20 mm"],
      [window.heavy_events ? window.hits + " / " + window.heavy_events : "—", "trường hợp mưa ≥50 mm bắt được"],
    ]) {
      const item = add(stats, "div", undefined, "result-stat");
      add(item, "strong", String(value));
      add(item, "span", label);
    }
    const target = get("issue-metrics");
    target.replaceChildren();
    const bestMAE = Math.min(...window.scores.map(({mae}) => mae ?? Infinity));
    const bestRMSE = Math.min(...window.scores.map(({rmse}) => rmse ?? Infinity));
    for (const score of window.scores) {
      const row = add(target, "tr");
      add(row, "th", score.model).scope = "row";
      add(row, "td", format(score.mae), score.mae === bestMAE ? "best" : "");
      add(row, "td", format(score.rmse), score.rmse === bestRMSE ? "best" : "");
      add(row, "td", format(score.bias));
    }
    get("event-detail").textContent = window.stations
      ? "Mưa ≥50 mm/24 giờ ở ngưỡng báo " + percent.format(window.cutoff) +
        " · Bỏ sót " + window.misses + " · Báo nhầm " + window.false_alarms + "."
      : "Kỳ này chưa đủ số đo đối chiếu.";
    const params = new URLSearchParams({issue: issue.id, day: String(day)});
    get("open-map").href = "/?" + params;
    get("download-issue").href = "/api/export.csv?" + params;
    renderErrors(window, issue);
    for (const button of dayButtons) button.setAttribute("aria-pressed", String(Number(button.dataset.checkDay) === day));
  }

  function renderResearch() {
    const aggregate = verification.retrospective_rmse;
    const max = Math.max(1, ...aggregate.map(({rmse}) => rmse));
    const chart = get("retrospective-chart");
    const key = add(chart, "div", undefined, "chart-key");
    for (const model of Object.values(modelStyles)) {
      const item = add(key, "span");
      add(item, "i").style.setProperty("--series", model.color);
      add(item, "span", model.name);
    }
    const groups = add(chart, "div", undefined, "retrospective-groups");
    for (const horizon of [1, 2, 3]) {
      const group = add(groups, "div", undefined, "rmse-group");
      add(group, "span", "Ngày " + horizon);
      const values = add(group, "div", undefined, "rmse-rows");
      for (const [id, style] of Object.entries(modelStyles)) {
        const metric = aggregate.find((row) => row.horizon === horizon && row.model === id);
        if (!metric) continue;
        const row = add(values, "div", undefined, "rmse-row");
        row.title = style.name + " · ngày " + horizon + " · " + format(metric.rmse) + " mm";
        row.setAttribute("role", "img");
        row.setAttribute("aria-label", row.title);
        const track = add(row, "div", undefined, "chart-track");
        const bar = add(track, "span", undefined, "chart-bar");
        bar.style.setProperty("--series", style.color);
        bar.style.setProperty("--extent", 100 * metric.rmse / max + "%");
        add(row, "span", format(metric.rmse), "chart-number");
      }
    }
    for (const row of verification.feature_holdout) {
      const entry = add(get("feature-results"), "div", undefined, "feature-line");
      add(entry, "span", "Ngày " + row.horizon + " · " + format(row.reference) + " → " + format(row.model));
      add(entry, "strong", "Giảm " + format(-row.difference) + " mm");
    }
    for (const row of verification.heavy_amount_variant) {
      const card = add(get("heavy-results"), "div", undefined, "result-stat");
      add(card, "small", "Ngày " + row.horizon);
      add(card, "strong", format(row.baseline) + " → " + format(row.adjusted));
      add(card, "span", "Giảm " + format(-row.change) + " mm trên " + row.cases + " lượt");
    }
  }

  get("source-check").addEventListener("click", async () => {
    get("source-check").disabled = true;
    try {
      await send("/api/source-check");
      notify("Đang hỏi GFS và Vrain…", "probe-feedback");
    } catch (error) {
      if (error.status === 401) window.location.replace("/login");
      else notify(error.message, "probe-feedback");
    } finally {
      await refreshStatus();
    }
  });
  get("check-issue").addEventListener("change", renderIssue);
  get("alerts-read-all").addEventListener("click", () => updateAlerts("read", {all: true}));
  get("alerts-delete-read").addEventListener("click", () => updateAlerts("delete", {all_read: true}));
  get("run-detail-close").addEventListener("click", () => {
    const current = document.querySelector('.run-ledger button[aria-pressed="true"]');
    selectedRun = undefined;
    updatePressedSlot();
    renderRunDetail();
    current?.focus();
  });
  for (const button of dayButtons) button.addEventListener("click", () => {
    if (!verification) return;
    day = Number(button.dataset.checkDay);
    renderIssue();
  });

  async function refreshVerification() {
    if (updatingResults || document.hidden) return;
    updatingResults = true;
    try {
      const updated = await api("/api/verification");
      if (JSON.stringify(updated) === JSON.stringify(verification)) return;
      const firstLoad = !verification;
      verification = updated;
      const control = get("check-issue");
      const selection = control.value || query.get("issue");
      control.replaceChildren();
      for (const issue of updated.replay_issues) {
        add(control, "option", time(issue.issue_utc) + (issue.mode === "prospective" ? " · Đã ghi" : " · Phát lại")).value = issue.id;
      }
      if (updated.replay_issues.some(({id}) => id === selection)) control.value = selection;
      renderIssue();
      renderProspective(updated.prospective_comparison);
      if (firstLoad) renderResearch();
      notify("");
    } catch (error) {
      if (error.status === 401) window.location.replace("/login");
      else notify("Chưa đọc được bảng kiểm chứng mới. Trang sẽ thử lại.");
    } finally {
      updatingResults = false;
    }
  }

  function renderProspective(data) {
    const results = get("prospective-results");
    results.replaceChildren();
    if (!data) return;
    const n = data.paired_issues.operations;
    const recorded = data.recorded_issues;
    get("prospective-summary").textContent = n
      ? `${n}/${recorded} lượt gần nhất có thực đo đủ để so sánh. RMSE trung bình giữa các trạm, mm/24 giờ.`
      : recorded ? `${recorded} lượt đã ghi. Đang chờ đủ ba ngày thực đo Vrain.`
        : "Chưa có lượt dự báo ngày nào được ghi trước 19:00.";
    if (!n) return;
    const groups = [
      ["operations", "LightGBM và các đối chứng", [
        ["predicted_mm", "LightGBM B"], ["gfs_mm", "GFS"], ["mos_mm", "MOS"],
      ]],
      ["features", "Đóng góp của năm biến GFS", [["n0_mm", "N0 · Nền"], ["n1_mm", "N1 · Thêm năm biến"]]],
    ];
    for (const [key, title, models] of groups) {
      const rows = data.rows.filter(({group}) => group === key);
      if (!rows.length) continue;
      const scroll = add(results, "div", undefined, "table-scroll prospective-table");
      scroll.tabIndex = 0;
      scroll.setAttribute("aria-label", title);
      const table = add(scroll, "table");
      add(table, "caption", `${title} · ${data.paired_issues[key]} lượt đã đối chiếu`);
      const heading = add(add(table, "thead"), "tr");
      for (const label of ["Hạn", ...models.map(([, name]) => name), "Cặp trạm–lượt"]) {
        add(heading, "th", label).scope = "col";
      }
      const body = add(table, "tbody");
      for (const row of rows) {
        const line = add(body, "tr");
        add(line, "th", "Ngày " + row.horizon).scope = "row";
        for (const [field] of models) add(line, "td", format(row.rmse[field]));
        add(line, "td", String(row.pairs));
      }
    }
  }

  const updateLabels = {
    pending: "Chờ xử lý", running: "Đang chạy", waiting: "Chờ mốc phát",
    done: "Xong", skipped: "Bỏ qua", warning: "Có lưu ý", failed: "Gặp lỗi",
  };
  const updateSummary = {
    idle: "Chưa có lượt cập nhật thủ công.",
    running: "Đang cập nhật dữ liệu trên máy này.",
    complete: "Đã xử lý xong. Xem kết quả từng công đoạn bên dưới.",
    partial: "Đã xử lý xong, có công đoạn gặp lỗi hoặc thiếu dữ liệu.",
    interrupted: "Lượt cập nhật bị ngắt. Bạn có thể chạy lại.",
  };
  const updateButton = get("data-update-start");
  const updateMessage = get("data-update-feedback");
  const updateSteps = [...document.querySelectorAll("[data-update-step]")];

  function renderUpdate(report) {
    const previouslyActive = updateActive;
    updateActive = report.status === "running";
    updateButton.disabled = startingUpdate || updateActive;
    const signature = JSON.stringify(report);
    if (signature === updateSignature) return;
    updateSignature = signature;
    let handled = 0;
    for (const row of updateSteps) {
      const step = report.steps[row.dataset.updateStep];
      row.dataset.status = step?.status ?? "";
      row.querySelector("span").textContent = updateLabels[step?.status] ?? "Chưa chạy";
      row.querySelector("small").textContent = step?.message ?? "";
      if (["done", "skipped", "warning", "failed"].includes(step?.status)) handled++;
    }
    get("data-update-progress").value = handled;
    const download = get("data-update-download");
    download.hidden = !report.export_ready;
    download.textContent = report.steps.export?.status === "done"
      ? "Tải tệp công khai" : "Tải tệp công khai đã lưu";
    const finished = report.finished_utc ? " " + clock.format(new Date(report.finished_utc)) + "." : "";
    updateMessage.textContent = (updateSummary[report.status] ?? "") + finished;
    if (previouslyActive && !updateActive) {
      refreshStatus();
      refreshVerification();
    }
  }

  async function loadUpdate() {
    if (checkingUpdate || startingUpdate) return;
    checkingUpdate = true;
    try {
      const report = await api("/api/admin/data-update");
      if (!startingUpdate) renderUpdate(report);
    } catch (error) {
      if (error.status === 401) window.location.replace("/login");
      else {
        updateSignature = undefined;
        updateMessage.textContent = "Chưa đọc được tiến độ. Trang sẽ thử lại.";
      }
    } finally {
      checkingUpdate = false;
    }
  }

  updateButton.addEventListener("click", async () => {
    if (startingUpdate || updateActive) return;
    startingUpdate = true;
    updateButton.disabled = true;
    try {
      renderUpdate(await send("/api/admin/data-update"));
    } catch (error) {
      updateMessage.textContent = error.message;
    } finally {
      startingUpdate = false;
      updateButton.disabled = updateActive;
    }
  });
  loadUpdate();
  document.addEventListener("visibilitychange", () => {
    if (!document.hidden) loadUpdate();
  });
  window.setInterval(() => {
    if (!document.hidden) loadUpdate();
  }, 3000);

  refreshStatus();
  refreshVerification();
  window.setInterval(() => {
    if (!document.hidden) refreshStatus();
  }, 30000);
  window.setInterval(refreshVerification, 90000);
})();
