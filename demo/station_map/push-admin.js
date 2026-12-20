"use strict";

(() => {
  const {api} = window.PBL6Portal;
  const get = (id) => document.getElementById(id);
  const form = get("push-form");
  if (!form) return;

  const selected = new Set();
  const names = new Map();
  const clock = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
  });
  const errors = {
    unknown_level: "Hãy chọn mức Có mưa hoặc Mưa lớn.",
    unknown_ward: "Hãy chọn xã hoặc phường trong danh sách.",
    no_recipients: "Chưa có thiết bị bật thông báo trong khu vực đã chọn.",
    push_unavailable: "Máy chủ chưa bật thông báo đẩy.",
    invalid_forecast_time: "Hãy chọn ngày và giờ dự báo còn ở phía trước theo giờ Việt Nam.",
  };
  let sending = false;
  let wards = [];

  const localFields = new Intl.DateTimeFormat("vi-VN", {
    timeZone: "Asia/Ho_Chi_Minh", year: "numeric", month: "2-digit", day: "2-digit",
    hour: "2-digit", minute: "2-digit", hourCycle: "h23",
  });
  function forecastFields(ms) {
    const parts = Object.fromEntries(localFields.formatToParts(ms).map(({type, value}) => [type, value]));
    return {date: [parts.year, parts.month, parts.day].join("-"), time: parts.hour + ":" + parts.minute};
  }

  const nextHour = forecastFields((Math.floor(Date.now() / 3600000) + 1) * 3600000);
  get("push-forecast-date").min = forecastFields(Date.now()).date;
  get("push-forecast-date").value = nextHour.date;
  get("push-forecast-time").value = nextHour.time;

  function add(parent, tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    parent.append(node);
    return node;
  }

  function searchable(value) {
    return value.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/đ/g, "d");
  }

  function renderSelection() {
    const labels = [...selected].map((code) => names.get(code));
    get("push-selection").textContent = labels.length ? labels.join(", ") : "Chưa chọn khu vực.";
    get("push-send").disabled = sending || !labels.length;
  }

  function renderWards() {
    const list = get("push-ward-list");
    const query = searchable(get("push-ward-search").value.trim());
    const focusCode = document.activeElement?.dataset.ward;
    const scroll = list.scrollTop;
    list.replaceChildren();
    const matches = wards.filter(({name}) => searchable(name).includes(query));
    for (const {code, name, recipients} of matches) {
      const label = add(list, "label", undefined, "push-ward-option");
      const input = add(label, "input");
      input.type = "checkbox";
      input.dataset.ward = code;
      input.checked = selected.has(code);
      input.disabled = sending;
      input.addEventListener("change", () => {
        if (input.checked) selected.add(code);
        else selected.delete(code);
        renderSelection();
      });
      add(label, "span", name);
      add(label, "small", recipients ? recipients + " thiết bị" : "Chưa có thiết bị");
      if (code === focusCode) input.focus({preventScroll: true});
    }
    if (!matches.length) add(list, "p", "Không tìm thấy xã hoặc phường.", "subtle");
    list.scrollTop = scroll;
    renderSelection();
  }

  function render(data) {
    get("push-summary").textContent = data.enabled ? `${data.subscribers} thiết bị đã bật thông báo` :
      data.reason || "Thông báo đẩy đang tắt trên máy chủ.";
    form.hidden = !data.enabled;
    if (!data.enabled) return;
    const sorted = [...data.wards].sort((a, b) => Number(Boolean(b.recipients)) - Number(Boolean(a.recipients))
      || a.name.localeCompare(b.name, "vi"));
    if (JSON.stringify(sorted) !== JSON.stringify(wards)) {
      wards = sorted;
      names.clear();
      for (const {code, name} of wards) names.set(code, name);
      for (const code of selected) if (!names.has(code)) selected.delete(code);
      renderWards();
    }
    const history = get("push-history");
    history.replaceChildren();
    if (data.broadcasts.length) add(history, "h3", "Lịch sử gửi");
    for (const item of data.broadcasts) {
      const card = add(history, "article");
      add(card, "strong", item.title);
      const target = item.ward_name ?? "Tất cả khu vực";
      const result = item.finished_utc
        ? `${item.delivered}/${item.recipients} lượt được dịch vụ đẩy chấp nhận`
        : `Đang gửi tới ${item.recipients} thiết bị`;
      add(card, "p", target);
      add(card, "p", `${clock.format(new Date(item.created_utc))} · ${result}`, "subtle");
    }
  }

  async function refresh() {
    try {
      render(await api("/api/admin/push"));
    } catch (error) {
      if (error.status === 401) window.location.replace("/login");
      else get("push-summary").textContent = "Chưa đọc được số thiết bị nhận cảnh báo.";
    }
  }

  async function request(body) {
    const response = await fetch("/api/admin/push/broadcast", {
      method: "POST",
      headers: {"Content-Type": "application/json"},
      body: JSON.stringify(body),
    });
    if (response.status === 401) {
      window.location.replace("/login");
      throw new Error("Phiên đăng nhập đã hết hạn.");
    }
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(errors[data.error] ?? "Chưa xử lý được cảnh báo. Hãy thử lại.");
    return data;
  }

  get("push-ward-search").addEventListener("input", renderWards);
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (sending || !selected.size) return;
    const fields = new FormData(form);
    const level = fields.get("push-level");
    const forecastAt = fields.get("forecast-date") + "T" + fields.get("forecast-time") + "+07:00";
    const payload = {level, forecast_at: forecastAt, wards: [...selected]};
    const chosen = [...selected];
    const feedback = get("push-feedback");
    sending = true;
    renderWards();
    feedback.textContent = "Đang đếm thiết bị đủ điều kiện…";
    try {
      const {recipients, forecast_label} = await request({...payload, preview: true});
      if (!recipients) {
        feedback.textContent = errors.no_recipients;
        return;
      }
      const label = level === "heavy" ? "Thông báo mưa lớn" : "Thông báo có mưa";
      const areas = chosen.map((code) => names.get(code)).join(", ");
      if (!window.confirm(`${label}\n${areas}, khoảng ${forecast_label}.\n\nGửi ngay tới ${recipients} thiết bị?`)) {
        feedback.textContent = "Đã hủy gửi.";
        return;
      }
      const sent = await request(payload);
      feedback.textContent = `Đang gửi dự báo tới ${sent.recipients} thiết bị.`;
      selected.clear();
      window.setTimeout(refresh, 1400);
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      sending = false;
      renderWards();
    }
  });

  refresh();
  window.setInterval(() => { if (!document.hidden && !sending) refresh(); }, 30000);
})();
