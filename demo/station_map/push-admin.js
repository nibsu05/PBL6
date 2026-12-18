"use strict";

// Announcements to phones that enabled alerts on the public site, and a count of who will receive them.
(() => {
  const {api} = window.PBL6Portal;
  const get = (id) => document.getElementById(id);
  const form = get("push-form");
  if (!form) return;
  const summary = get("push-summary");
  const feedback = get("push-feedback");
  const history = get("push-history");
  const ward = get("push-ward");
  const clock = new Intl.DateTimeFormat("en-GB", {
    timeZone: "Asia/Ho_Chi_Minh", day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", hour12: false,
  });
  const errors = {
    invalid_length: "Tiêu đề cần 1–60 ký tự và nội dung 1–180 ký tự.",
    unknown_ward: "Xã, phường không có trong danh sách.",
    push_unavailable: "Máy chủ chưa bật thông báo đẩy.",
  };
  let sending = false;
  let wardsFilled = false;

  function add(parent, tag, text, className) {
    const node = document.createElement(tag);
    if (text !== undefined) node.textContent = text;
    if (className) node.className = className;
    parent.append(node);
    return node;
  }

  function render(data) {
    if (!data.enabled) {
      summary.textContent = data.reason || "Thông báo đẩy đang tắt trên máy chủ.";
      form.hidden = true;
      return;
    }
    form.hidden = false;
    summary.textContent = `${data.subscribers} điện thoại đang nhận · ${data.daily} nhận mưa ngày mai · `
      + `${data.hourly} nhận mưa 6 giờ tới · ${data.with_location} dùng vị trí hiện tại.`;
    if (!wardsFilled) {
      ward.append(...data.wards.map(({code, name}) => new Option(name, code)));
      wardsFilled = true;
    }
    history.replaceChildren();
    if (data.broadcasts.length) add(history, "h3", "Đã gửi gần đây");
    for (const item of data.broadcasts) {
      const card = add(history, "article");
      add(card, "strong", item.title);
      add(card, "p", item.body);
      const target = item.ward_name ? "Gửi tới " + item.ward_name : "Gửi tới tất cả";
      const result = item.finished_utc
        ? `${item.delivered}/${item.recipients} đã nhận${item.failed ? ", " + item.failed + " lỗi" : ""}`
        : `đang gửi tới ${item.recipients} điện thoại`;
      add(card, "p", `${clock.format(new Date(item.created_utc))} · ${target} · ${result}`, "subtle");
    }
  }

  async function refresh() {
    try {
      render(await api("/api/admin/push"));
    } catch (error) {
      if (error.status === 401) window.location.replace("/login");
      else summary.textContent = "Chưa đọc được danh sách người nhận. Trang sẽ thử lại.";
    }
  }

  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (sending) return;
    const title = get("push-title-input").value.trim();
    const body = get("push-body-input").value.trim();
    const target = ward.value || null;
    const audience = target ? ward.selectedOptions[0].textContent : "tất cả người nhận";
    if (!window.confirm(`Gửi “${title}” tới ${audience}?`)) return;
    sending = true;
    get("push-send").disabled = true;
    feedback.textContent = "Đang gửi…";
    try {
      const result = await fetch("/api/admin/push/broadcast", {
        method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify({title, body, ward: target}),
      });
      const data = await result.json().catch(() => ({}));
      if (result.status === 401) return window.location.replace("/login");
      if (!result.ok) throw new Error(errors[data.error] || "Chưa gửi được thông báo. Hãy thử lại.");
      feedback.textContent = `Đang gửi tới ${data.recipients} điện thoại.`;
      form.reset();
      window.setTimeout(refresh, 1500);
    } catch (error) {
      feedback.textContent = error.message;
    } finally {
      sending = false;
      get("push-send").disabled = false;
    }
  });

  refresh();
  window.setInterval(() => { if (!document.hidden) refresh(); }, 30000);
})();
