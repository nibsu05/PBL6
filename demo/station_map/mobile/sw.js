"use strict";

// Forecasts must always come from the network. The worker only keeps an offline page
// so the installed app can explain a lost connection instead of showing a browser error.
const CACHE = "pbl6-mobile-v1";
const OFFLINE = "/mobile/offline.html";
const SHELL = [OFFLINE, "/mobile/icon-192.png"];

self.addEventListener("install", (event) => {
  event.waitUntil(caches.open(CACHE).then((cache) => cache.addAll(SHELL)).then(() => self.skipWaiting()));
});

self.addEventListener("activate", (event) => {
  event.waitUntil(caches.keys()
    .then((keys) => Promise.all(keys.filter((key) => key !== CACHE).map((key) => caches.delete(key))))
    .then(() => self.clients.claim()));
});

self.addEventListener("fetch", (event) => {
  if (event.request.mode !== "navigate") {
    // Only the offline page's own icon is served from the cache when the network fails.
    if (new URL(event.request.url).pathname === "/mobile/icon-192.png") {
      event.respondWith(fetch(event.request).catch(async () => (await caches.match("/mobile/icon-192.png")) ?? Response.error()));
    }
    return;
  }
  event.respondWith(fetch(event.request).catch(async () => (await caches.match(OFFLINE)) ?? Response.error()));
});

// Rain alerts and announcements from the server. Each one opens the map at the matching period.
function pageUrl(value) {
  const url = new URL(typeof value === "string" ? value : "/", self.location.origin);
  return url.origin === self.location.origin ? url.href : self.location.origin + "/";
}

self.addEventListener("push", (event) => {
  let message = {};
  try {
    message = event.data ? event.data.json() : {};
  } catch {
    message = {body: event.data ? event.data.text() : ""};
  }
  event.waitUntil(self.registration.showNotification(message.title || "Mưa Đà Nẵng", {
    body: message.body || "",
    icon: "/mobile/icon-192.png",
    badge: "/mobile/badge-96.png",
    tag: message.tag || undefined,
    renotify: Boolean(message.tag),
    lang: "vi",
    data: {url: pageUrl(message.url)},
  }));
});

self.addEventListener("notificationclick", (event) => {
  event.notification.close();
  const target = pageUrl(event.notification.data && event.notification.data.url);
  event.waitUntil(self.clients.matchAll({type: "window", includeUncontrolled: true}).then(async (windows) => {
    const open = windows.find((client) => new URL(client.url).origin === self.location.origin);
    if (!open) return self.clients.openWindow(target);
    const moved = await open.navigate(target).catch(() => null);
    return (moved || open).focus();
  }));
});
