"use strict";

// Rain alert settings on the phone. The ward for the current location is found on the device,
// so only ward codes and the browser's push address reach the server.
(() => {
  const get = (id) => document.getElementById(id);
  const sheet = get("m-alerts");
  if (!sheet) return;
  const ui = {
    on: get("m-alerts-on"), state: get("m-alerts-state"), form: get("m-alerts-form"),
    home: get("m-home"), hereOn: get("m-here-on"), hereState: get("m-here-state"),
    daily: get("m-daily"), hourly: get("m-hourly"), test: get("m-test"),
    feedback: get("m-alerts-feedback"), blocked: get("m-alerts-blocked"), blockedText: get("m-alerts-blocked-text"),
  };
  const levels = [...sheet.querySelectorAll('input[name="m-level"]')];
  const SETTINGS = "pbl6-alerts";
  const WARDS = "pbl6-wards-v1";
  const HERE_EVERY = 30 * 60 * 1000;
  const hereText = ui.hereState.textContent;
  const clock = new Intl.DateTimeFormat("vi-VN", {timeZone: "Asia/Ho_Chi_Minh", hour: "2-digit", minute: "2-digit", hourCycle: "h23"});
  let config = null;
  let wards = null;
  let saving = null;
  let saveTimer = 0;
  let locating = false;

  const settings = Object.assign({home: "", hereOn: false, here: null, hereAt: 0, daily: true, hourly: true, level: "strong"},
    read(SETTINGS));

  function read(key) {
    try { return JSON.parse(window.localStorage.getItem(key)) ?? {}; } catch { return {}; }
  }

  function remember() {
    try { window.localStorage.setItem(SETTINGS, JSON.stringify(settings)); } catch { /* private mode */ }
  }

  function say(text, tone = "") {
    ui.feedback.textContent = text;
    ui.feedback.dataset.tone = tone;
  }

  function block(text) {
    ui.blocked.hidden = !text;
    ui.blockedText.textContent = text || "";
    ui.on.disabled = Boolean(text);
  }

  function supportProblem() {
    const standalone = window.matchMedia("(display-mode: standalone)").matches || navigator.standalone;
    if (/iPhone|iPad|iPod/.test(navigator.userAgent) && !standalone) {
      return "Trên iPhone, chọn Chia sẻ → Thêm vào Màn hình chính, rồi mở Mưa Đà Nẵng từ biểu tượng để bật thông báo.";
    }
    if (!window.isSecureContext || !("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
      return "Trình duyệt này chưa hỗ trợ thông báo đẩy. Hãy mở trang bằng Chrome trên Android.";
    }
    return "";
  }

  function keyBytes(text) {
    const raw = atob((text + "=".repeat((4 - text.length % 4) % 4)).replace(/-/g, "+").replace(/_/g, "/"));
    return Uint8Array.from(raw, (char) => char.charCodeAt(0));
  }

  async function registration() {
    return navigator.serviceWorker.getRegistration("/").then((found) => found || navigator.serviceWorker.register("/sw.js"))
      .then(() => navigator.serviceWorker.ready);
  }

  async function subscription() {
    return (await registration()).pushManager.getSubscription();
  }

  async function post(path, body) {
    const response = await fetch(path, {method: "POST", headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)});
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw Object.assign(new Error(data.error || "request_failed"), {status: response.status});
    return data;
  }

  async function loadWards() {
    if (wards) return wards;
    const cached = read(WARDS);
    if (cached.version === 1 && Date.now() - (cached.saved || 0) < 7 * 864e5) {
      wards = cached.areas;
    } else {
      const response = await fetch("/push/wards");
      if (!response.ok) throw new Error("wards_unavailable");
      const data = await response.json();
      wards = data.areas;
      try { window.localStorage.setItem(WARDS, JSON.stringify({version: 1, saved: Date.now(), areas: wards})); } catch { /* quota */ }
    }
    const options = wards.map(({code, name}) => new Option(name, code));
    ui.home.replaceChildren(new Option("Chọn xã, phường", ""), ...options);
    ui.home.value = settings.home;
    return wards;
  }

  function wardName(code) {
    return wards?.find((area) => area.code === code)?.name ?? "";
  }

  function inside(point, ring) {
    let hit = false;
    for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
      const [xi, yi] = ring[i];
      const [xj, yj] = ring[j];
      if ((yi > point[1]) !== (yj > point[1]) && point[0] < (xj - xi) * (point[1] - yi) / (yj - yi) + xi) hit = !hit;
    }
    return hit;
  }

  function wardAt(longitude, latitude) {
    const point = [longitude, latitude];
    return wards.find(({polygons}) => polygons.some(([outer, ...holes]) => inside(point, outer)
      && !holes.some((hole) => inside(point, hole))))?.code ?? null;
  }

  function position() {
    return new Promise((resolve, reject) => navigator.geolocation.getCurrentPosition(resolve, reject,
      {enableHighAccuracy: false, maximumAge: 10 * 60 * 1000, timeout: 20000}));
  }

  function renderHere() {
    if (!settings.hereOn) {
      ui.hereState.textContent = hereText;
    } else if (locating) {
      ui.hereState.textContent = "Đang xác định xã, phường…";
    } else if (settings.hereAt && settings.here) {
      ui.hereState.textContent = `Đang ở ${wardName(settings.here) || "khu vực đã lưu"} · cập nhật ${clock.format(settings.hereAt)}`;
    } else if (settings.hereAt) {
      ui.hereState.textContent = `Ngoài khu vực dự báo · kiểm tra ${clock.format(settings.hereAt)}`;
    } else {
      ui.hereState.textContent = "Chưa có vị trí. Mở lại ứng dụng để cập nhật.";
    }
  }

  async function locate() {
    if (!settings.hereOn || locating || !("geolocation" in navigator)) return false;
    locating = true;
    renderHere();
    try {
      const [{coords}] = await Promise.all([position(), loadWards()]);
      settings.here = wardAt(coords.longitude, coords.latitude);
      settings.hereAt = Date.now();
      remember();
      return true;
    } catch (error) {
      if (error.code === 1) {
        settings.hereOn = false;
        ui.hereOn.checked = false;
        remember();
        say("Bạn chưa cho phép vị trí. Thông báo vẫn gửi cho nơi bạn sống.", "warn");
      } else {
        say("Chưa lấy được vị trí. Ứng dụng sẽ thử lại lần sau.", "warn");
      }
      return false;
    } finally {
      locating = false;
      renderHere();
    }
  }

  function render(active) {
    ui.on.checked = active;
    ui.form.disabled = !active;
    ui.state.textContent = active
      ? (settings.home || settings.hereOn ? "Đang bật" : "Đang bật · hãy chọn nơi bạn sống")
      : "Đang tắt";
    ui.home.value = settings.home;
    ui.hereOn.checked = settings.hereOn;
    ui.daily.checked = settings.daily;
    ui.hourly.checked = settings.hourly;
    for (const input of levels) input.checked = input.value === settings.level;
    renderHere();
  }

  async function save(hereUpdated = false) {
    const current = await subscription();
    if (!current) return;
    const here = settings.hereOn ? settings.here : null;
    const body = {subscription: current.toJSON(), home: settings.home || null, here, here_updated: Boolean(hereUpdated && here),
      daily: settings.daily, hourly: settings.hourly, level: settings.level};
    saving = post("/push/subscribe", body);
    try {
      await saving;
      say("Đã lưu cài đặt.", "ok");
    } catch (error) {
      say(error.status === 429 ? "Máy chủ đang bận, cài đặt sẽ được lưu ở lần mở sau." : "Chưa lưu được cài đặt. Hãy kiểm tra kết nối.", "warn");
    } finally {
      saving = null;
    }
  }

  function saveSoon(hereUpdated = false) {
    window.clearTimeout(saveTimer);
    saveTimer = window.setTimeout(() => save(hereUpdated), 350);
  }

  async function enable() {
    if (Notification.permission === "denied") {
      render(false);
      say("Thông báo đang bị chặn. Mở ⋮ → Cài đặt trang (hoặc biểu tượng ổ khóa) và cho phép Thông báo.", "warn");
      return;
    }
    const permission = await Notification.requestPermission();
    if (permission !== "granted") {
      render(false);
      say("Bạn chưa cho phép thông báo.", "warn");
      return;
    }
    try {
      const worker = await registration();
      const current = await worker.pushManager.getSubscription()
        ?? await worker.pushManager.subscribe({userVisibleOnly: true, applicationServerKey: keyBytes(config.public_key)});
      settings.enabled = true;
      remember();
      render(true);
      await loadWards().catch(() => null);
      const located = await locate();
      await save(located);
      if (!settings.home) ui.home.focus();
      return current;
    } catch {
      render(false);
      say("Chưa đăng ký được thông báo. Hãy thử lại khi có mạng.", "warn");
    }
  }

  async function disable() {
    settings.enabled = false;
    remember();
    render(false);
    const current = await subscription().catch(() => null);
    if (!current) return;
    const endpoint = current.endpoint;
    await current.unsubscribe().catch(() => false);
    await post("/push/unsubscribe", {endpoint}).catch(() => null);
    say("Đã tắt thông báo.");
  }

  ui.on.addEventListener("change", () => (ui.on.checked ? enable() : disable()));
  ui.home.addEventListener("change", () => {
    settings.home = ui.home.value;
    remember();
    render(true);
    saveSoon();
  });
  ui.hereOn.addEventListener("change", async () => {
    settings.hereOn = ui.hereOn.checked;
    if (!settings.hereOn) settings.here = null;
    remember();
    render(true);
    saveSoon(settings.hereOn && await locate());
  });
  for (const input of [ui.daily, ui.hourly]) {
    input.addEventListener("change", () => {
      settings.daily = ui.daily.checked;
      settings.hourly = ui.hourly.checked;
      remember();
      saveSoon();
    });
  }
  for (const input of levels) {
    input.addEventListener("change", () => {
      settings.level = levels.find((item) => item.checked)?.value ?? "strong";
      remember();
      saveSoon();
    });
  }
  ui.test.addEventListener("click", async () => {
    ui.test.disabled = true;
    try {
      if (saving) await saving.catch(() => null);
      const current = await subscription();
      if (!current) throw Object.assign(new Error("not_subscribed"), {status: 404});
      await post("/push/test", {endpoint: current.endpoint});
      say("Đã gửi. Thông báo thử sẽ hiện sau vài giây.", "ok");
    } catch (error) {
      if (error.status === 404) {
        await save();
        say("Đã đăng ký lại. Hãy bấm gửi thử thêm lần nữa.", "warn");
      } else {
        say(error.status === 429 ? "Vừa gửi thử. Hãy chờ một phút." : "Chưa gửi được thông báo thử.", "warn");
      }
    } finally {
      window.setTimeout(() => { ui.test.disabled = false; }, 1500);
    }
  });

  // Keep the current ward fresh while the app is in use; the web cannot read location in the background.
  async function refreshHere() {
    if (!ui.on.checked || !settings.hereOn || document.hidden) return false;
    if (Date.now() - (settings.hereAt || 0) < HERE_EVERY) return false;
    const permission = await navigator.permissions?.query({name: "geolocation"}).catch(() => null);
    if (permission && permission.state !== "granted") return false;
    if (!await locate()) return false;
    saveSoon(true);
    return true;
  }
  document.addEventListener("visibilitychange", () => refreshHere());

  new MutationObserver(() => {
    if (!sheet.hidden) loadWards().then(renderHere).catch(() => say("Chưa tải được danh sách xã, phường.", "warn"));
  }).observe(sheet, {attributes: true, attributeFilter: ["hidden"]});

  async function start() {
    render(false);
    const problem = supportProblem();
    if (problem) return block(problem);
    try {
      const response = await fetch("/push/config", {cache: "no-store"});
      config = response.ok ? await response.json() : null;
    } catch {
      config = null;
    }
    if (!config?.enabled) return block("Máy chủ chưa bật thông báo đẩy. Bạn vẫn xem dự báo trên bản đồ như bình thường.");
    block("");
    const current = await subscription().catch(() => null);
    const granted = Notification.permission === "granted";
    if (current && granted) {
      render(true);
      await loadWards().catch(() => null);
      renderHere();
      // Re-send the settings so a server that lost the address, or a renewed address, stays in sync.
      if (!await refreshHere()) saveSoon();
    } else if (settings.enabled && granted) {
      await enable();
    }
  }
  start();
})();
