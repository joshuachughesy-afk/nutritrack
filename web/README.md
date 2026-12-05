# Sapling in the browser (Claude artifact)

`sapling.html` is a single-page version of Sapling that runs entirely in the browser, built to be published as a
Claude artifact so it can be used inside a chat. It uses the same food list, targets, scoring, streaks, pacing,
supplement templates, tree images and forest valley as the Python app, exported by `tools/export_web.py`.

Build the folder it needs:

```bash
mkdir -p build/web/forest && cp web/sapling.html build/web/ && cp -r src/assets/trees build/web/ && cp src/assets/logo.png build/web/
python tools/export_web.py build/web path/to/a/copy-of-a-sapling.db   # writes data.json (and shifts example history)
```

The forest frames (`forest30/{winter,christmas}_000.jpg` … `_357.jpg`, 120 per theme, one every 3°) are rendered with `tools/render_forest_frames.py`, so the camera plays at 30 fps when you drag or fly around.
Saved data lives in the viewer's private artifact storage when signed in, otherwise in that browser.

The same page is also the installable web app: `tools/build_web_app.py` wraps it (manifest, service worker, icons) into `relay/public`, which the Cloudflare Worker serves at `/`. In that build (`window.SAPLING_APP`) the Add food sheet can search USDA through the Worker and Open Food Facts directly, and Profile has backup and restore.
