// Sapling service worker: the app shell and pictures work offline; food search always goes to the network.
const VERSION = "sapling-a5ecc31c8d";
const SHELL = ["/", "/data.json", "/manifest.webmanifest", "/icons/icon-192.png", "/logo.png"];
self.addEventListener("install", e => { e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== VERSION && k !== "img").map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET" || u.origin !== location.origin || u.pathname.startsWith("/fdc/") || u.pathname === "/health") return;
  if (/\.(png|jpg|jpeg|webp)$/.test(u.pathname) && !u.pathname.startsWith("/icons/")) {   // trees and forest frames: cache as they're seen
    e.respondWith(caches.open("img").then(async c => { const hit = await c.match(r); if (hit) return hit;
      const res = await fetch(r); if (res.ok) c.put(r, res.clone()); return res; }));
    return;
  }
  e.respondWith(fetch(r).then(res => { if (res.ok) { const copy = res.clone(); caches.open(VERSION).then(c => c.put(r, copy)); } return res; })
    .catch(() => caches.match(r, { ignoreSearch: true }).then(hit => hit || (r.mode === "navigate" ? caches.match("/") : Response.error()))));
});
