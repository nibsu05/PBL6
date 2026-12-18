"use strict";

// Bottom menu, start screen, connection notice and install prompt for phones.
// The shared map keeps its own controls; this layer only opens and closes them.
(() => {
  const phone = window.matchMedia("(max-width: 680px)");
  const get = (id) => document.getElementById(id);
  const shown = (id) => Boolean(get(id)) && !get(id).hidden;
  const splash = get("m-splash");
  const tabs = [...get("m-nav").querySelectorAll("button")];
  const panels = [["rain", "rain-panel", "rain-toggle"], ["time", "timeline-panel", "timeline-toggle"]];
  const sheets = {about: "m-about", alerts: "m-alerts"};
  let ready = false;
  let offerInstall = false;

  function hideSplash() {
    if (splash.hidden || splash.classList.contains("m-leaving")) return;
    splash.classList.add("m-leaving");
    window.setTimeout(() => { splash.hidden = true; }, 280);
  }

  function splashError(text) {
    splash.classList.remove("m-leaving");
    splash.hidden = false;
    get("m-splash-text").textContent = text;
    splash.querySelector(".m-splash-bar").hidden = true;
    get("m-retry").hidden = false;
  }

  function activeTab() {
    const sheet = Object.keys(sheets).find((name) => shown(sheets[name]));
    if (sheet) return sheet;
    return panels.find(([, panel]) => shown(panel))?.[0] ?? "map";
  }

  function sync() {
    if (shown("workspace")) {
      ready = true;
      hideSplash();
    } else if (shown("load-error")) {
      splashError("Chưa tải được dự báo. Máy chủ của nhóm có thể đang tạm nghỉ, hãy thử lại sau ít phút.");
    }
    const active = activeTab();
    for (const tab of tabs) {
      if (tab.dataset.tab === active) tab.setAttribute("aria-current", "page");
      else tab.removeAttribute("aria-current");
    }
    const rain = tabs.find(({dataset}) => dataset.tab === "rain");
    rain.disabled = !get("rain-toggle") || get("rain-toggle").hidden;
    // On the bare map, repeat the period and status that the rain list states at its top.
    const context = get("m-context");
    const period = get("rain-period")?.textContent.trim() ?? "";
    context.textContent = period;
    const bareMap = active === "map" && !shown("tools-panel") && !shown("station-panel");
    context.hidden = !period || !bareMap;
    // The install offer waits on the bare map so it never covers a list or a station card.
    get("m-install").hidden = !(offerInstall && bareMap && get("m-offline").hidden);
  }

  function open(name) {
    if (!ready) return;
    for (const [sheet, id] of Object.entries(sheets)) get(id).hidden = name !== sheet;
    for (const [tab, panel, toggle] of panels) {
      if (shown(panel) !== (tab === name)) get(toggle)?.click();
    }
    if (shown("tools-panel")) get("close-tools")?.click();
    if (name === "map" && shown("station-panel")) get("close-station")?.click();
    if (sheets[name]) get(sheets[name]).scrollTop = 0;
    sync();
  }

  for (const tab of tabs) {
    tab.addEventListener("click", () => {
      // A second tap on the open panel returns to the map, as in native tab bars.
      open(tab.dataset.tab === activeTab() && tab.dataset.tab !== "map" ? "map" : tab.dataset.tab);
    });
  }

  const watch = new MutationObserver(sync);
  for (const id of ["workspace", "load-error", "rain-panel", "timeline-panel", "tools-panel", "station-panel", "rain-toggle",
                    "m-alerts", "m-about"]) {
    if (get(id)) watch.observe(get(id), {attributes: true, attributeFilter: ["hidden"]});
  }
  if (get("rain-period")) watch.observe(get("rain-period"), {childList: true, characterData: true, subtree: true});

  get("m-retry").addEventListener("click", () => window.location.reload());
  window.setTimeout(() => {
    if (!ready && !shown("load-error")) splashError("Mạng đang chậm. Bạn có thể chờ thêm hoặc thử lại.");
  }, 25000);

  // The map keeps the last snapshot during a failed refresh, so say when the server cannot be reached.
  const offline = get("m-offline");
  async function checkConnection() {
    if (document.hidden || !ready) return false;
    try {
      const response = await fetch("/api/account", {cache: "no-store", signal: AbortSignal.timeout(8000)});
      offline.hidden = response.ok;
    } catch {
      offline.hidden = false;
    }
    sync();
    return offline.hidden;
  }
  offline.querySelector("button").addEventListener("click", async () => {
    if (await checkConnection()) window.location.reload();
  });
  window.setInterval(checkConnection, 30000);
  window.addEventListener("online", checkConnection);
  window.addEventListener("offline", () => { if (ready) { offline.hidden = false; sync(); } });
  document.addEventListener("visibilitychange", checkConnection);

  // Offer installation once, after the map has opened, and only where the browser supports it.
  let deferred = null;
  const dismissed = () => {
    try { return window.localStorage.getItem("pbl6-install-dismissed") === "1"; } catch { return true; }
  };
  window.addEventListener("beforeinstallprompt", (event) => {
    event.preventDefault();
    deferred = event;
    if (!phone.matches || dismissed()) return;
    window.setTimeout(() => { offerInstall = Boolean(deferred); sync(); }, 4000);
  });
  const closeOffer = () => { offerInstall = false; sync(); };
  get("m-install-yes").addEventListener("click", async () => {
    closeOffer();
    if (!deferred) return;
    deferred.prompt();
    await deferred.userChoice.catch(() => null);
    deferred = null;
  });
  get("m-install-no").addEventListener("click", () => {
    closeOffer();
    try { window.localStorage.setItem("pbl6-install-dismissed", "1"); } catch { /* private mode */ }
  });
  window.addEventListener("appinstalled", () => { deferred = null; closeOffer(); });

  if ("serviceWorker" in navigator && window.isSecureContext) {
    navigator.serviceWorker.register("/sw.js").catch(() => {});
  }
  sync();
})();
