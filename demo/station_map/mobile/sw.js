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
