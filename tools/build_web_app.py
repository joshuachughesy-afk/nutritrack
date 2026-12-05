"""Assemble the installable web app that the Cloudflare Worker serves (relay/public).

web/sapling.html is the page; this wraps it as a standalone document (manifest, iOS home-screen tags, service worker)
and writes the icons. The data, tree and forest images in relay/public are committed (see web/README.md for how they
are made). Run:  python tools/build_web_app.py
"""
import hashlib
import json
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "relay" / "public"
ICON = ROOT / "src" / "assets" / "icon.png"
ACCENT, BG = "#1f7a4d", "#f5f6f1"

HEAD = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="theme-color" content="{BG}" media="(prefers-color-scheme: light)">
<meta name="theme-color" content="#121a15" media="(prefers-color-scheme: dark)">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="Sapling">
<meta name="apple-mobile-web-app-status-bar-style" content="default">
<meta name="description" content="Sapling: fuel your training, cover every nutrient and grow a forest.">
<link rel="manifest" href="/manifest.webmanifest">
<link rel="apple-touch-icon" href="/icons/apple-touch-icon.png">
<link rel="icon" type="image/png" sizes="192x192" href="/icons/icon-192.png">
<style>*,*::before,*::after{{box-sizing:border-box}}html,body{{margin:0}}</style>
<script>window.SAPLING_APP = true;</script>
</head>
<body>
"""

TAIL = """
<script>
if ("serviceWorker" in navigator) addEventListener("load", () => navigator.serviceWorker.register("/sw.js").catch(() => {}));
</script>
</body>
</html>
"""

SW = """// Sapling service worker: the app shell and pictures work offline; food search always goes to the network.
const VERSION = "__VERSION__";
const SHELL = ["/", "/data.json", "/manifest.webmanifest", "/icons/icon-192.png", "/logo.png"];
self.addEventListener("install", e => { e.waitUntil(caches.open(VERSION).then(c => c.addAll(SHELL)).then(() => self.skipWaiting())); });
self.addEventListener("activate", e => { e.waitUntil(caches.keys().then(ks => Promise.all(ks.filter(k => k !== VERSION && k !== "img").map(k => caches.delete(k)))).then(() => self.clients.claim())); });
self.addEventListener("fetch", e => {
  const r = e.request, u = new URL(r.url);
  if (r.method !== "GET" || u.origin !== location.origin || u.pathname.startsWith("/fdc/") || u.pathname === "/health") return;
  if (/\\.(png|jpg|jpeg|webp)$/.test(u.pathname) && !u.pathname.startsWith("/icons/")) {   // trees and forest frames: cache as they're seen
    e.respondWith(caches.open("img").then(async c => { const hit = await c.match(r); if (hit) return hit;
      const res = await fetch(r); if (res.ok) c.put(r, res.clone()); return res; }));
    return;
  }
  e.respondWith(fetch(r).then(res => { if (res.ok) { const copy = res.clone(); caches.open(VERSION).then(c => c.put(r, copy)); } return res; })
    .catch(() => caches.match(r, { ignoreSearch: true }).then(hit => hit || (r.mode === "navigate" ? caches.match("/") : Response.error()))));
});
"""


def main() -> None:
    page = (ROOT / "web" / "sapling.html").read_text()
    html = HEAD + page + TAIL
    (OUT / "index.html").write_text(html)

    version = hashlib.sha256((html + (OUT / "data.json").read_text()).encode()).hexdigest()[:10]
    (OUT / "sw.js").write_text(SW.replace("__VERSION__", f"sapling-{version}"))

    (OUT / "manifest.webmanifest").write_text(json.dumps({
        "name": "Sapling", "short_name": "Sapling", "description": "Fuel your training. Cover every nutrient. Grow a forest.",
        "start_url": "/", "scope": "/", "display": "standalone", "orientation": "portrait",
        "background_color": BG, "theme_color": ACCENT, "categories": ["health", "fitness", "food"],
        "icons": [{"src": "/icons/icon-192.png", "sizes": "192x192", "type": "image/png", "purpose": "any"},
                  {"src": "/icons/icon-512.png", "sizes": "512x512", "type": "image/png", "purpose": "any"},
                  {"src": "/icons/maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"}],
    }, indent=1))

    icons = OUT / "icons"
    icons.mkdir(exist_ok=True)
    src = Image.open(ICON).convert("RGB")
    for name, size in (("icon-192", 192), ("icon-512", 512), ("apple-touch-icon", 180)):
        src.resize((size, size), Image.LANCZOS).save(icons / f"{name}.png", optimize=True)
    # maskable: keep the artwork inside the central safe zone on a flat background of the icon's own edge colour
    pad = Image.new("RGB", (512, 512), src.getpixel((4, 4)))
    pad.paste(src.resize((410, 410), Image.LANCZOS), (51, 51))
    pad.save(icons / "maskable-512.png", optimize=True)
    Image.open(ROOT / "src" / "assets" / "logo.png").save(OUT / "logo.png")
    print("built", OUT, "service worker", version)


if __name__ == "__main__":
    main()
