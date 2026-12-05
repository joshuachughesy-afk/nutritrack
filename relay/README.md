# Sapling web app + USDA relay

This Worker does two jobs: it serves the installable Sapling web app from `public/` at `/` (so it works as a home-screen app on a phone), and it relays USDA food searches at `/fdc/...`.
Rebuild `public/index.html` after changing `web/sapling.html` with `python tools/build_web_app.py`.

A tiny Cloudflare Worker so people using Sapling get lab-verified USDA food data without their own API key.

* Forwards only `GET /fdc/v1/foods/search` (query, dataType, pageSize ≤ 50, pageNumber) and `GET /fdc/v1/food/{id}`.
* Adds the owner's key on the server (secret `USDA_KEY`); the app never sees it.
* Caches responses at the edge for 7 days and limits each visitor to 60 requests a minute.
* Doesn't pass USDA error bodies through, and stores nothing about who searched.

```bash
npx wrangler deploy
npx wrangler secret put USDA_KEY      # paste your api.data.gov key
node --test                           # unit tests
```

**Deploying from the Cloudflare dashboard (Workers Builds, connected to this repo):** set *Root directory* to `relay`,
leave the build command empty, deploy command `npx wrangler deploy`, non-production branch deploy command
`npx wrangler versions upload`. The `name` in `wrangler.toml` must match the Worker's name in the dashboard. Add the key
under Settings → Variables and Secrets as a **Secret** named `USDA_KEY`. Check it with `GET /` (returns
`{"ok":true,...}`) and `GET /fdc/v1/foods/search?query=oats`.

Live relay: <https://nutritrack.joshuachughesy.workers.dev> (set as `DEFAULT_RELAY` in `src/nutritrack/core/online.py`).

The app uses the relay when no personal key is set (Profile → Help & feedback → Advanced shows which is in use).
