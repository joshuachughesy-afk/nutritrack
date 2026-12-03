"""Export Sapling's real data and logic tables for the in-chat web version."""
import json, sqlite3, sys
from dataclasses import replace
from datetime import date, timedelta
sys.path.insert(0, "src")
from nutritrack.core.foods import FOODS
from nutritrack.core.nutrition import MICROS, GOALS, Profile, day_targets
from nutritrack.core.training import TRAINING
from nutritrack.core.supplements import SUPP_TEMPLATES
from nutritrack.core.garden import STAGES, LEVELS, SPECIES, REWARDS, TREE_DAY

OUT = sys.argv[1]
db = sys.argv[2]
YESTERDAY = date(2026, 12, 2)

# shift the demo history so it ends yesterday (Nov 25 -> Dec 2: +7 days)
c = sqlite3.connect(db)
for t in ("entries", "water", "doses", "days"):
    for delta in ("+1000 days", "-993 days"):
        c.execute(f"update {t} set date = date(date, '{delta}')")
c.execute("delete from entries where date > ?", (YESTERDAY.isoformat(),))
c.execute("delete from water where date > ?", (YESTERDAY.isoformat(),))
c.execute("delete from doses where date > ?", (YESTERDAY.isoformat(),))
c.execute("delete from days where date > ?", (YESTERDAY.isoformat(),))
c.commit(); c.close()

from nutritrack.store import Store
from nutritrack.service import Service
import nutritrack.service as svcmod
svcmod.today_key = lambda: (YESTERDAY + timedelta(days=1)).isoformat()
st = Store(db); svc = Service(st)

foods = [{"id": f.id, "name": f.name, "cat": f.category, "sv": [[s.label, s.g] for s in f.servings],
          "n": {k: round(v, 3) for k, v in f.per100.items() if v}} for f in FOODS]
micros = [{"key": m.key, "label": m.label, "unit": m.unit, "limit": m.limit, "scope": m.ul_scope} for m in MICROS]

targets = {}
for sex in ("male", "female"):
    for tt in TRAINING:
        for goal in GOALS:
            base = Profile(sex=sex, age=32, height_cm=180 if sex == "male" else 167, weight_kg=84.7 if sex == "male" else 66,
                           activity="very", goal=goal, training_type=tt, training_load="high",
                           training_days=(1, 2, 4, 5, 6), carb_cycling=True)
            for dt in ("training", "rest"):
                t = day_targets(base, dt == "training", 0)
                targets[f"{sex}|{tt}|{goal}|{dt}"] = {
                    "kcal": t.kcal, "protein": t.protein, "carbs": t.carbs, "fat": t.fat, "tdee": t.tdee, "bmr": t.bmr,
                    "water": t.water.base + t.water.training, "waterBase": t.water.base, "waterTraining": t.water.training,
                    "gkg": {k: round(v, 2) for k, v in t.gkg.items()},
                    "micros": {k: [mt.target, mt.ul] for k, mt in t.micros.items()}}

training = {k: {"name": v.name, "emphasis": v.emphasis, "examples": v.examples, "carbFirst": v.carb_first,
                "tips": list(v.tips)} for k, v in TRAINING.items()}
supps = [{"tid": s.tid, "name": s.name, "dose": s.dose_label, "food": s.with_food, "times": list(s.times),
          "n": s.n, "creatine": getattr(s, "creatine_g", 0) or 0} for s in SUPP_TEMPLATES]

history = []
d = YESTERDAY - timedelta(days=41)
while d <= YESTERDAY:
    k = d.isoformat()
    sc = svc.day_score(k)
    tot = svc.totals(k)
    t = svc.targets_for(k)
    ents = st.entries(k)
    if ents or sc is not None:
        history.append({"date": k, "score": sc, "species": svc.species_for(k),
                        "kcal": round(tot.total["kcal"]), "protein": round(tot.total["protein"]),
                        "carbs": round(tot.total["carbs"]), "fat": round(tot.total["fat"]), "water": round(tot.water_ml),
                        "target": t.kcal,
                        "entries": [{"meal": e["meal"], "name": e["name"], "amount": e["amount_label"],
                                     "kcal": round(e["n"]["kcal"])} for e in ents]})
    d += timedelta(days=1)

data = {"foods": foods, "micros": micros, "targets": targets, "training": training, "goals": {k: v[0] for k, v in GOALS.items()},
        "supps": supps, "stages": [[lo, n, msg] for lo, n, msg in STAGES], "levels": LEVELS, "treeDay": TREE_DAY,
        "species": {k: {"name": s.name, "level": s.level} for k, s in SPECIES.items()},
        "rewards": [{"key": r.key, "name": r.name, "blurb": r.blurb, "kind": r.kind, "need": r.need} for r in REWARDS],
        "history": history}
json.dump(data, open(f"{OUT}/data.json", "w"), separators=(",", ":"))
print(len(history), "history days;", round(len(json.dumps(data)) / 1024), "KB")
