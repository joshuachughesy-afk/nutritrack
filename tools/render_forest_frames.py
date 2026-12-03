"""Render the forest valley at 3-degree steps (120 frames per theme) as JPEGs for 30 fps playback."""
# Usage: python tools/render_forest_frames.py build/web   (reads build/web/data.json, writes build/web/forest30/)
import io
import json
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import date, timedelta

sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "src"))
from PIL import Image  # noqa: E402

from nutritrack.core import render3d  # noqa: E402
from nutritrack.core.garden import level_info, stage_for, summarize_history, unlocked_rewards  # noqa: E402

OUT = sys.argv[1]
data = json.load(open(f"{OUT}/data.json"))
today = date(2026, 12, 3)
start = today - timedelta(days=today.weekday() + 7 * 7)
hist = summarize_history([(h["date"], h["score"]) for h in data["history"]], today.isoformat())
rewards = tuple(unlocked_rewards(hist, level_info(hist.points).level))
base = [((date.fromisoformat(h["date"]) - start).days, h["species"], stage_for(h["score"]))
        for h in data["history"] if h["score"] is not None and date.fromisoformat(h["date"]) >= start]
THEMES = {"winter": (tuple(base), rewards),
          "christmas": (tuple((s, "pine", st) for s, _, st in base), rewards + ("lights", "star", "presents"))}


def job(args):
    theme, a = args
    trees, extras = THEMES[theme]
    png = render3d.forest_png(trees, a, 640, 400, "winter", extras)
    Image.open(io.BytesIO(png)).convert("RGB").save(f"{OUT}/forest30/{theme}_{a:03d}.jpg", "JPEG", quality=80,
                                                    optimize=True, progressive=True)
    return a


if __name__ == "__main__":
    import os
    os.makedirs(f"{OUT}/forest30", exist_ok=True)
    jobs = [(t, a) for t in THEMES for a in range(0, 360, 3)]
    with ProcessPoolExecutor() as ex:
        for _ in ex.map(job, jobs, chunksize=4):
            pass
    print(len(jobs), "frames")
