"""Today: how am I doing and what do I eat next?

Order: header → calories & macros (with an "expected by now" pin and one coaching line) → your tree → meals →
water and supplements → a short nutrient summary (full list on demand) → morning weigh-in.
"""
from __future__ import annotations

import math
from datetime import date, datetime
from typing import TYPE_CHECKING

import flet as ft
import flet.canvas as cv

from ..core.garden import STAGES, TREE_DAY, growth_tips, stage_for
from ..core.nutrition import MACROS, MICROS, fmt, micro_status
from ..core.pacing import compute_pace, day_min, sleep_min, to_min
from ..core.themes import christmas_greeting
from ..service import pretty_date, shift, today_key
from . import add_food, motion
from . import components as cx
from . import theme as th
from .day_review import save_entries_as_plan
from .tree_view import TreeView

if TYPE_CHECKING:
    from .app import App

MEALS = [("breakfast", "Breakfast", ft.Icons.EGG_ALT_OUTLINED), ("lunch", "Lunch", ft.Icons.LUNCH_DINING_OUTLINED),
         ("dinner", "Dinner", ft.Icons.DINNER_DINING_OUTLINED), ("snacks", "Snacks", ft.Icons.COOKIE_OUTLINED)]


# Cards a small change can refresh on their own (see App.refresh): name -> builder(app, targets, totals).
CARDS = {
    "summary": lambda app, t, tot: _summary(app, t, tot),
    "tree": lambda app, t, tot: _tree_card(app),
    "water": lambda app, t, tot: _water(app, t, tot),
    "supps": lambda app, t, tot: _supp_checklist(app),
    "micros": lambda app, t, tot: _micros(app, t, tot),
}


def card(app: "App", name: str, t=None, tot=None) -> ft.Control | None:
    """Build one named card, tagged so App.refresh can find and swap it later."""
    t = t or app.svc.targets_for(app.date)
    tot = tot or app.svc.totals(app.date)
    c = CARDS[name](app, t, tot)
    if c is not None:
        c.data = name
    return c


def build(app: "App") -> list[ft.Control]:
    svc, key = app.svc, app.date
    t = svc.targets_for(key)
    tot = svc.totals(key)
    from . import recap
    controls: list[ft.Control] = [_header(app)]
    banner = _holiday_banner(app)
    if banner:
        controls.append(banner)
    controls.append(_day_type(app, t))
    if recap.due(app):
        controls.append(recap.card(app))
    controls.append(card(app, "summary", t, tot))
    tree = card(app, "tree", t, tot)
    if tree:
        controls.append(tree)
    controls.append(_meals(app))
    controls.append(ft.ResponsiveRow([ft.Container(card(app, "water", t, tot), col={"xs": 12, "md": 6}),
                                      ft.Container(card(app, "supps", t, tot), col={"xs": 12, "md": 6})],
                                     spacing=16, run_spacing=16))
    controls.append(card(app, "micros", t, tot))
    if key == today_key() and app.store.day(key).get("weight_kg") is None and app.store.get("weighin_skip") != key:
        controls.append(_weigh_in(app))
    return controls


# ---------- header ----------
def _greeting(hour: int | None = None) -> str:
    h = datetime.now().hour if hour is None else hour
    if 4 <= h < 12:
        return "Good morning"
    if 12 <= h < 17:
        return "Good afternoon"
    return "Good evening" if h >= 17 else "Up late"  # 00:00–03:59: a new day has started, but it's night


def _header(app: "App") -> ft.Control:
    def move(d):
        motion.haptic("select")
        app.date = shift(app.date, d)
        app.render()

    def picked(e):
        v = e.control.value
        if v:
            app.go("today", v.date().isoformat() if hasattr(v, "date") else v.isoformat())

    def pick_date(_):
        app.page.show_dialog(ft.DatePicker(value=date.fromisoformat(app.date), first_date=date(2020, 1, 1),
                                           last_date=date.fromisoformat(today_key()), on_change=picked))

    is_today = app.date == today_key()
    sub = date.fromisoformat(app.date).strftime("%A, %d %B")
    title = _greeting() if is_today else pretty_date(app.date)
    nav = ft.Row([
        ft.IconButton(ft.Icons.CHEVRON_LEFT_ROUNDED, on_click=lambda _: move(-1), tooltip="Previous day",
                      style=ft.ButtonStyle(bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH)),
        ft.IconButton(ft.Icons.CHEVRON_RIGHT_ROUNDED, on_click=lambda _: move(1), tooltip="Next day", disabled=is_today,
                      style=ft.ButtonStyle(bgcolor=ft.Colors.SURFACE_CONTAINER_HIGH)),
    ], spacing=6)
    date_line = ft.Container(ft.Row([th.muted(sub.upper() if is_today else sub, th.T.CAPTION, font_family=th.FONT_SEMI),
                                     ft.Icon(ft.Icons.EXPAND_MORE_ROUNDED, size=16, color=th.MUTED)], spacing=2, tight=True),
                             on_click=pick_date, tooltip="Pick a date")
    left: list[ft.Control] = [date_line, th.title(title, 26)]
    if not is_today:
        left.append(ft.Container(th.chip("Back to today", th.ACCENT), on_click=lambda _: app.go("today", today_key()),
                                 padding=ft.Padding.only(top=4)))
    return ft.Row([ft.Column(left, spacing=0, expand=True), nav], vertical_alignment=ft.CrossAxisAlignment.START)


def _day_type(app: "App", t) -> ft.Control:
    def change(v):
        motion.haptic("select")
        app.store.set_day(app.date, day_type=v)
        app.render()

    return cx.tabs([("training", "Training day"), ("rest", "Rest day")], t.day_type, change)


def _holiday_banner(app: "App") -> ft.Control | None:
    """A small greeting on holidays, shown on today until dismissed."""
    hol = app.svc.theme(app.date).holiday
    if not hol or app.date != today_key() or app.store.get("holiday_seen") == f"{hol.key}:{app.date}":
        return None

    def dismiss(_):
        app.store.set("holiday_seen", f"{hol.key}:{app.date}")
        app.render()

    if hol.key == "christmas":  # an advent card: the countdown big, on Christmas red and green
        d = date.fromisoformat(app.date)
        n = (date(d.year, 12, 25) - d).days
        line = christmas_greeting(d).split(". ", 1)
        lead = ft.Column([ft.Text(str(n), size=34, font_family=th.FONT_BOLD, color="#fff8ee"),
                          ft.Text("sleep" if n == 1 else "sleeps", size=th.T.CAPTION, color="#fff8ee")],
                         spacing=0, tight=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER) if n > 0 else \
            ft.Icon(ft.Icons.STAR_ROUNDED, color="#ffd84d", size=40)
        title = "until Christmas" if n > 0 else line[0]
        rest = line[1] if n > 1 else (line[1] if len(line) > 1 else "")
        return ft.Container(ft.Row([
            ft.Container(lead, width=60, alignment=ft.Alignment.CENTER),
            ft.Column([ft.Text(title, size=th.T.HEADLINE - 1, font_family=th.FONT_BOLD, color="#fff8ee"),
                       ft.Text(rest, size=th.T.LABEL, color="#fff1e6")], spacing=2, expand=True, tight=True),
            ft.IconButton(ft.Icons.CLOSE_ROUNDED, icon_size=16, tooltip="Dismiss", on_click=dismiss, icon_color="#fff1e6"),
        ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.only(left=10, top=12, bottom=12, right=4), border_radius=th.R.LG, shadow=th.SHADOW,
            gradient=ft.LinearGradient(begin=ft.Alignment.TOP_LEFT, end=ft.Alignment.BOTTOM_RIGHT,
                                       colors=["#b3261e", "#7a1418", "#1f5c3a"], stops=[0.0, 0.55, 1.0]))

    return ft.Container(ft.Row([
        ft.Icon(getattr(ft.Icons, hol.icon + "_ROUNDED", getattr(ft.Icons, hol.icon, ft.Icons.CELEBRATION_ROUNDED)), color=th.ink(hol.accent)),
        ft.Text(christmas_greeting(date.fromisoformat(app.date)) if hol.key == "christmas" else hol.greeting,
                size=th.T.LABEL, expand=True),
        ft.IconButton(ft.Icons.CLOSE_ROUNDED, icon_size=16, tooltip="Dismiss", on_click=dismiss),
    ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        padding=ft.Padding.only(left=12, top=4, bottom=4, right=4), border_radius=th.R.MD,
        bgcolor=ft.Colors.with_opacity(0.14, hol.accent))


# ---------- calories, macros and pace ----------
def _ring(app: "App", eaten: float, target: float, size: int = 148) -> ft.Control:
    frac = min(eaten / target, 1.0) if target else 0.0
    over = eaten > target * 1.05
    stroke = 14
    start = motion.start_value(f"ring:{app.date}", frac)
    colors = ["#e0473f", "#f2622e"] if over else [th.ACCENT_SOFT, th.ACCENT, th.ACCENT_SOFT]
    paint = ft.Paint(stroke_width=stroke, style=ft.PaintingStyle.STROKE, stroke_cap=ft.StrokeCap.ROUND,
                     gradient=ft.SweepGradient(colors=colors, center=ft.Alignment.CENTER, start_angle=0,
                                               end_angle=2 * math.pi, rotation=-math.pi / 2))
    box = (stroke / 2, stroke / 2, size - stroke, size - stroke)
    value = cv.Arc(*box, start_angle=-math.pi / 2, sweep_angle=max(0.001, start * 2 * math.pi), paint=paint)
    canvas = cv.Canvas(shapes=[
        cv.Arc(*box, start_angle=0, sweep_angle=2 * math.pi,
               paint=ft.Paint(stroke_width=stroke, style=ft.PaintingStyle.STROKE,
                              color=ft.Colors.with_opacity(0.12, ft.Colors.ON_SURFACE))),
        value], width=size, height=size)
    if abs(start - frac) > 0.001:
        def setter(v):
            value.sweep_angle = max(0.001, v * 2 * math.pi)
        motion.task(lambda: motion.tween(setter, start, frac, 750, canvas.update))
    remaining = target - eaten
    center = ft.Column([th.display(fmt(abs(remaining)), 30),
                        th.muted("kcal left" if remaining >= 0 else "kcal over", th.T.CAPTION)],
                       spacing=0, horizontal_alignment=ft.CrossAxisAlignment.CENTER, tight=True)
    return ft.Stack([canvas, ft.Container(center, width=size, height=size, alignment=ft.Alignment.CENTER)],
                    width=size, height=size)


def _pace_rows(app: "App", t, tot):
    """Pace rows when they mean something (today, after the first meal), else None."""
    if app.date != today_key():
        return None, ""
    now = datetime.now()
    sched = app.store.schedule()
    m = day_min(sched, now.hour * 60 + now.minute)
    if m < to_min(sched["breakfast"]) + 30 or m > sleep_min(sched):
        return None, f"Pace check starts after breakfast ({sched['breakfast']})." if m < to_min(sched["breakfast"]) + 30 else ""
    rows = compute_pace(t, tot.total, tot.water_ml, sched, m)
    if all(r.status == "early" for r in rows):
        return None, f"Pace check starts after breakfast ({sched['breakfast']})."
    return {r.key: r for r in rows}, ""


def _join(words: list[str]) -> str:
    return words[0] if len(words) == 1 else ", ".join(words[:-1]) + " and " + words[-1]


def coach_line(rows, water_fmt, next_meal: str, logged: bool) -> tuple[bool, str]:
    """One plain, kind sentence about pace (on_track, text). Replaces the list of numbers it used to show."""
    relevant = [r for r in rows if r.status != "early"]
    if not logged:
        return False, "Nothing logged yet today. Add what you've had so far to see how you're pacing."
    if not relevant:
        return True, "Early in the day. Your targets are set."
    food_behind = [r for r in relevant if r.status == "behind" and r.unit != "ml"]
    water = next((r for r in relevant if r.unit == "ml" and r.status == "behind"), None)
    ahead = [r for r in relevant if r.status == "ahead" and not r.ahead_ok]
    parts = []
    if food_behind:
        names = [r.label.lower() for r in food_behind]
        catch = "snacks" if next_meal == "snacks" else next_meal
        parts.append(f"A bit behind on {_join(names)} for this time of day. Your {catch} can catch you up")
    if water:
        parts.append(f"{'Also, d' if parts else 'D'}rink about {water_fmt(max(0, water.gap))} over the next few hours")
    if ahead:
        parts.append(f"Ahead on {_join([r.label.lower() for r in ahead])}, so go a little lighter on "
                     f"{'it' if len(ahead) == 1 else 'them'} later")
    if not parts:
        return True, "Right on pace. Nice work."
    return False, ". ".join(parts) + "."


def _summary(app: "App", t, tot) -> ft.Control:
    total = tot.total
    pace, early_msg = _pace_rows(app, t, tot)
    order = [MACROS[1], MACROS[0], MACROS[2]] if t.training.carb_first else list(MACROS)
    macros = []
    for key, label, _ in order:
        target = t.macro(key)
        pct = total[key] / target if target else 0
        left = target - total[key]
        r = pace.get(key) if pace else None
        macros.append(ft.Column([
            ft.Row([th.dot(th.MACRO_COLORS[key]), ft.Text(label, size=th.T.LABEL, font_family=th.FONT_SEMI)], spacing=6),
            ft.Text(spans=[ft.TextSpan(fmt(total[key]), ft.TextStyle(size=16, font_family=th.FONT_BOLD)),
                           ft.TextSpan(f" / {target} g", ft.TextStyle(size=th.T.CAPTION, color=th.MUTED))]),
            th.bar(pct, th.MACRO_COLORS[key], height=9, key=f"macro:{app.date}:{key}",
                   marker=r.share if r and r.status != "early" else None),
            th.muted(f"{fmt(-left)} g over" if pct > 1.1 else f"{fmt(max(0, left))} g left", th.T.CAPTION),
        ], spacing=5, expand=True))

    tr = t.training
    day = "Training day" if t.day_type == "training" else "Rest day"
    side = ft.Column([
        ft.Column([th.muted("Eaten", th.T.CAPTION, font_family=th.FONT_SEMI), th.display(fmt(total["kcal"]), 22)], spacing=0),
        ft.Column([th.muted("Target", th.T.CAPTION, font_family=th.FONT_SEMI), th.display(f"{t.kcal:,}", 22)], spacing=0),
        th.muted(day + (" · more carbs" if t.cycling and t.day_type == "training" else
                        " · lighter carbs" if t.cycling else ""), th.T.CAPTION),
    ], spacing=8)

    # One coaching line instead of a second table of bars.
    if pace:
        on, text = coach_line(list(pace.values()), app.svc.water_fmt, app.current_meal(), total["kcal"] > 0)
        coach = cx.note(text, "good" if on else "info", icon=ft.Icons.CHECK_CIRCLE_OUTLINE_ROUNDED if on else ft.Icons.TIMER_OUTLINED)
    elif early_msg:
        coach = cx.note(early_msg, "info", icon=ft.Icons.WB_TWILIGHT_ROUNDED)
    else:
        coach = None

    def explain(_):
        cx.info_sheet(
            app.page, f"{tr.name} · {tr.emphasis.lower()}",
            th.muted(f"Your daily burn is about {t.tdee:,} kcal. Your target is {t.kcal:,} kcal today"
                     + (" (training days get more carbs; rest days fewer, with the same weekly total)." if t.cycling else "."),
                     th.T.LABEL),
            ft.Text(f"Per kg of body weight: carbs {t.gkg['carbs']:.1f} g · protein {t.gkg['protein']:.1f} g · "
                    f"fat {t.gkg['fat']:.1f} g", size=th.T.LABEL),
            *[ft.Row([ft.Text("•"), ft.Text(tip, size=th.T.LABEL, expand=True)], vertical_alignment=ft.CrossAxisAlignment.START)
              for tip in tr.tips],
            th.muted("The black pin on each bar shows where you'd expect to be by now, based on your meal times.", th.T.CAPTION))

    plan = ft.Container(ft.Row([ft.Icon(ft.Icons.BOLT_ROUNDED, size=16, color=th.ink(th.emphasis_color(tr.emphasis))),
                                ft.Text(f"{tr.name.split(' (')[0]} · {tr.emphasis.lower()}", size=th.T.CAPTION,
                                        font_family=th.FONT_SEMI, color=th.ink(th.emphasis_color(tr.emphasis))),
                                ft.Icon(ft.Icons.INFO_OUTLINE_ROUNDED, size=14, color=th.MUTED)], spacing=4, tight=True),
                        padding=ft.Padding.symmetric(horizontal=10, vertical=5), border_radius=th.R.PILL,
                        bgcolor=ft.Colors.with_opacity(0.14, th.emphasis_color(tr.emphasis)), on_click=explain,
                        tooltip="Why these targets?")
    return th.card(ft.Row([_ring(app, total["kcal"], t.kcal), side], spacing=22, alignment=ft.MainAxisAlignment.CENTER),
                   ft.Row(macros, spacing=14, vertical_alignment=ft.CrossAxisAlignment.START),
                   *([coach] if coach else []), ft.Row([plan]), spacing=16)


# ---------- the tree ----------
def _tree_card(app: "App") -> ft.Control | None:
    svc, key = app.svc, app.date
    is_today = key == today_key()
    frozen = app.store.day(key)["garden"]
    if not is_today and not frozen and not svc.has_log(key):
        return None
    ds, t, tot = svc.live_score(key)
    score = frozen["score"] if frozen else ds.score
    stage = stage_for(score)
    nxt = STAGES[stage + 1] if stage + 1 < len(STAGES) else None
    grew = bool(getattr(app, "grew", False)) and is_today

    theme = svc.theme(key)
    tree = TreeView(svc.species_for(key), stage, size=128, grew=grew, on_tap=lambda _: app.go("garden"),
                    season=theme.season, decor=theme.decor)
    track = ft.Row([ft.Container(height=6, expand=True, border_radius=99,
                                 bgcolor=th.ACCENT_SOFT if score >= lo else ft.Colors.with_opacity(0.22, ft.Colors.ON_SURFACE),
                                 animate=ft.Animation(500, ft.AnimationCurve.EASE_OUT))
                    for lo, _, _ in STAGES[1:]], spacing=4)
    now_h = datetime.now().hour
    if is_today and score < 40 and now_h < 4:
        status = "A new day has started. Sleep well; your tree grows with breakfast."
    elif is_today and score < 40 and now_h < 11:
        status = "Just waking up. Breakfast gets it growing."
    elif is_today:
        status = f"{nxt[0] - score} points to a {nxt[1].lower()}" if nxt else STAGES[stage][2]
    else:
        status = "Final tree for this day" + (" · a full tree day" if score >= TREE_DAY else "")
    info: list[ft.Control] = [
        ft.Row([ft.Column([th.muted("Today's tree" if is_today else "This day's tree", th.T.CAPTION, font_family=th.FONT_SEMI),
                           ft.Text(STAGES[stage][1], size=th.T.HEADLINE + 2, font_family=th.FONT_BOLD)], spacing=0, expand=True),
                ft.Text(spans=[ft.TextSpan(str(score), ft.TextStyle(size=28, font_family=th.FONT_BOLD)),
                               ft.TextSpan("/100", ft.TextStyle(size=th.T.CAPTION, color=th.MUTED))])],
               vertical_alignment=ft.CrossAxisAlignment.END),
        track, th.muted(status, th.T.CAPTION),
    ]
    if is_today:
        _, h = svc.history()

        def shield_info(_):
            cx.info_sheet(app.page, "Streaks and shields",
                          th.muted(f"A day of {TREE_DAY}+ points grows a full tree and keeps your streak going. Every 7 days "
                                   "in a row earns a shield (you can hold 2). A shield covers one missed day, so a busy "
                                   "day doesn't wipe out your streak.", th.T.LABEL))
        pills = [ft.Container(th.pill(ft.Icons.LOCAL_FIRE_DEPARTMENT_ROUNDED, f"{h.streak} days" if h.streak else "Start a streak",
                                      th.FIRE), on_click=shield_info,
                              tooltip=f"{h.streak}-day streak")]
        if h.shields:
            pills.append(ft.Container(th.pill(ft.Icons.SHIELD_ROUNDED, str(h.shields), th.SHIELD),
                                      on_click=shield_info, tooltip=f"{h.shields} shield{'s' if h.shields > 1 else ''}: "
                                                                    "each covers one missed day"))
        info.append(ft.Row(pills, spacing=6, wrap=True, run_spacing=6))
    sky = ft.LinearGradient(begin=ft.Alignment.TOP_CENTER, end=ft.Alignment.BOTTOM_CENTER, colors=th.SKY[app.dark])
    from . import ambient
    # the seasonal effect plays over the tree only, so it never crosses the text beside it
    tree_box = ft.Container(ft.Stack([tree.control, ambient.layer(app, theme.ambient, 6)], width=140, height=150),
                            width=140)
    items: list[ft.Control] = [ft.Row([tree_box, ft.Column(info, spacing=8, expand=True)],
                                      spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER)]
    if is_today and svc.has_log(key):  # tips only once there's a day to build on
        scheduled, taken = svc.dose_counts(key)
        tips = growth_tips(ds, t, tot.total, tot.water_ml, scheduled, taken, svc.gaps(key, 2), svc.water_fmt)
        # Calories and water already have their own cards, so lead with the tip they don't show.
        tips = sorted(tips, key=lambda tp: (("kcal" in tp.text or "water" in tp.text.lower()), -tp.gain))[:2]
        for tip in tips:
            items.append(ft.Row([th.chip(f"+{round(tip.gain)}", th.ACCENT), ft.Text(tip.text, size=th.T.LABEL, expand=True)],
                                spacing=8, vertical_alignment=ft.CrossAxisAlignment.CENTER))
    return th.card(*items, gradient=sky, padding=14, spacing=8)


# ---------- meals ----------
def _meal(app: "App", meal: str, label: str, icon) -> ft.Control:
    entries = [e for e in app.store.entries(app.date) if e["meal"] == meal]
    kcal = sum(e["n"]["kcal"] for e in entries)

    def remove(entry):
        motion.haptic("light")
        app.store.remove_entry(entry["id"])
        app.render()
        app.toast(f"Removed {entry['name']}", undo=lambda: app.store.restore_entry(entry))

    def open_add(_):
        motion.haptic("light")
        add_food.open_sheet(app, meal)

    yesterday = [e for e in app.store.entries(shift(app.date, -1)) if e["meal"] == meal]

    def copy(_):
        motion.haptic("medium")
        ids = [app.store.add_entry(app.date, meal, e["name"], e["n"], food_id=e["food_id"], grams=e["grams"],
                                   amount_label=e["amount_label"]) for e in yesterday]
        app.render()
        app.toast(f"Copied {len(ids)} item{'s' if len(ids) != 1 else ''} from yesterday",
                  undo=lambda: [app.store.remove_entry(i) for i in ids if i])

    photos = [_photo_row(app, meal, ph) for ph in app.svc.photos(app.date, meal)]

    head_actions: list[ft.Control] = []
    if not entries and yesterday:
        head_actions.append(ft.TextButton("Repeat", icon=ft.Icons.REPLAY_ROUNDED, on_click=copy,
                                          tooltip=f"Copy yesterday's {label.lower()}"))
    head_actions.append(ft.IconButton(ft.Icons.ADD_ROUNDED, tooltip=f"Add to {label.lower()}", on_click=open_add,
                                      style=ft.ButtonStyle(bgcolor=ft.Colors.with_opacity(0.14, th.ACCENT)),
                                      icon_color=th.ACCENT, icon_size=20))
    sub_text = f"{fmt(kcal)} kcal · {len(entries)} item{'s' if len(entries) != 1 else ''}" if entries else \
        ("Photo to log" if photos else "Nothing yet")
    header = ft.Row([
        ft.Container(ft.Icon(icon, size=18, color=th.ACCENT if entries else th.MUTED), padding=7, border_radius=th.R.SM,
                     bgcolor=ft.Colors.with_opacity(0.12 if entries else 0.06, th.ACCENT if entries else ft.Colors.ON_SURFACE)),
        ft.Column([ft.Text(label, size=th.T.BODY, font_family=th.FONT_SEMI),
                   th.muted(sub_text, th.T.CAPTION, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)], spacing=0, expand=True),
        *head_actions], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER)
    if not entries:  # an empty meal is just its header row
        return ft.Column([header, *photos], spacing=8, tight=True)

    rows: list[ft.Control] = []
    for e in entries:
        n = e["n"]
        row = ft.Container(ft.Row([
            _food_glyph(app, e),
            ft.Column([ft.Text(e["name"], size=th.T.BODY - 1, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                               font_family=th.FONT_SEMI),
                       th.muted(f"{e['amount_label']} · P {round(n['protein'])} · C {round(n['carbs'])} · F {round(n['fat'])}",
                                th.T.CAPTION, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)],
                      spacing=1, expand=True),
            ft.Text(fmt(n["kcal"]), size=th.T.BODY, font_family=th.FONT_BOLD),
            ft.Icon(ft.Icons.CHEVRON_RIGHT_ROUNDED, size=18, color=th.MUTED),
        ], vertical_alignment=ft.CrossAxisAlignment.CENTER, spacing=8),
            padding=ft.Padding.only(left=8, right=4, top=7, bottom=7), border_radius=th.R.MD,
            bgcolor=ft.Colors.SURFACE_CONTAINER_LOW, ink=True,
            on_click=lambda _, e=e: (motion.haptic("select"), add_food.open_sheet(app, meal, edit=e)))
        swipe_bg = ft.Container(ft.Row([ft.Icon(ft.Icons.DELETE_OUTLINE_ROUNDED, color=ft.Colors.WHITE), ft.Text("Remove", color=ft.Colors.WHITE)],
                                       alignment=ft.MainAxisAlignment.END), bgcolor=th.STATUS_COLORS["over"], border_radius=th.R.MD,
                                padding=ft.Padding.only(right=16))
        rows.append(ft.Dismissible(content=row, key=e["id"], dismiss_direction=ft.DismissDirection.END_TO_START,
                                   background=swipe_bg, secondary_background=swipe_bg,
                                   on_dismiss=lambda _, e=e: remove(e)))

    save = ft.TextButton("Save meal", icon=ft.Icons.BOOKMARK_ADD_OUTLINED,
                         on_click=lambda _: save_entries_as_plan(app, entries, "meal", f"My {label.lower()}"),
                         style=ft.ButtonStyle(padding=ft.Padding.symmetric(horizontal=8)))
    return ft.Column([header, *photos, *rows, ft.Row([save], alignment=ft.MainAxisAlignment.END)], spacing=6, tight=True)


FOOD_GLYPHS = {"Protein": (ft.Icons.SET_MEAL_ROUNDED, "#4c7cf0"), "Dairy": (ft.Icons.LOCAL_DRINK_ROUNDED, "#5aa9d6"),
               "Grains": (ft.Icons.BAKERY_DINING_ROUNDED, "#e0a33d"), "Legumes": (ft.Icons.GRAIN_ROUNDED, "#a0663c"),
               "Fruit": (ft.Icons.APPLE_ROUNDED if hasattr(ft.Icons, "APPLE_ROUNDED") else ft.Icons.SPA_ROUNDED, "#e0473f"),
               "Vegetables": (ft.Icons.ECO_ROUNDED, "#2f9a5a"), "Nuts & fats": (ft.Icons.EGG_ROUNDED, "#c08a3e"),
               "Recipe": (ft.Icons.MENU_BOOK_ROUNDED, "#7b61ff")}


def _food_glyph(app: "App", e: dict) -> ft.Control:
    """A small tinted tile showing what kind of food it is, so a meal reads at a glance."""
    f = app.svc.find_food(e["food_id"]) if e.get("food_id") else None
    cat = "Recipe" if f is not None and f.source == "recipe" else (f.category if f is not None else "")
    icon, col = FOOD_GLYPHS.get(cat, (ft.Icons.RESTAURANT_ROUNDED, "#8a948f"))
    return ft.Container(ft.Icon(icon, size=16, color=th.ink(col)), width=32, height=32, border_radius=10,
                        alignment=ft.Alignment.CENTER, bgcolor=ft.Colors.with_opacity(0.14, col))


def _meals(app: "App") -> ft.Control:
    """All four meals in one card, separated by hairlines, instead of four boxes stacked down the screen."""
    total = sum(e["n"]["kcal"] for e in app.store.entries(app.date))
    sections: list[ft.Control] = []
    for i, (m, label, icon) in enumerate(MEALS):
        if i:
            sections.append(ft.Divider(height=14, thickness=1, color=ft.Colors.with_opacity(0.5, ft.Colors.OUTLINE_VARIANT)))
        sections.append(_meal(app, m, label, icon))
    return th.card(th.heading("Meals", f"{fmt(total)} kcal", icon=ft.Icons.RESTAURANT_ROUNDED), *sections, spacing=10)


def _photo_row(app: "App", meal: str, ph: dict) -> ft.Control:
    """A meal photo saved to log later: tap Log it to open Add food with the photo as a reminder."""
    import base64

    def discard(_):
        app.svc.remove_photo(ph["id"])
        app.render()
        app.toast("Photo removed", undo=lambda: app.store.set("photo_queue", app.store.get("photo_queue", []) + [ph]))

    return ft.Container(ft.Row([
        ft.Image(src=base64.b64decode(ph["thumb"]), width=52, height=52, fit=ft.BoxFit.COVER, border_radius=10)
        if ph.get("thumb") else ft.Container(ft.Icon(ft.Icons.PHOTO_CAMERA_OUTLINED, color=th.ACCENT), width=52, height=52,
                                             border_radius=10, alignment=ft.Alignment.CENTER,
                                             bgcolor=ft.Colors.with_opacity(0.12, th.ACCENT)),
        ft.Column([ft.Text("Photo to log", size=th.T.LABEL + 1, font_family=th.FONT_SEMI),
                   th.muted(f"Saved {ph['created'][11:16]}", th.T.CAPTION)], spacing=0, expand=True),
        ft.FilledTonalButton("Log it", on_click=lambda _: add_food.open_sheet(app, meal, photo=ph)),
        ft.IconButton(ft.Icons.CLOSE_ROUNDED, icon_size=18, tooltip="Discard photo", on_click=discard),
    ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
        padding=8, border_radius=th.R.MD, bgcolor=ft.Colors.with_opacity(0.08, th.ACCENT))


# ---------- micronutrients ----------
def _micro_rows(t, tot) -> list[tuple]:
    out = []
    for m in MICROS:
        target = t.micros[m.key]
        pct, status = micro_status(m, target, tot.total[m.key], tot.supps[m.key])
        out.append((m, target, pct, status))
    return out


def micro_row(m, target, pct, status, tot) -> ft.Control:
    """One nutrient: bar capped at 100% (food solid, supplements lighter), a check when covered, a warning above the
    safe maximum. The percentage text is never colour-only."""
    color = {"met": th.ACCENT_SOFT, "ok-limit": th.ACCENT_SOFT, "over": "#e08a2b"}.get(status, th.MACRO_COLORS["protein"])
    food_pct = min(tot.food[m.key] / target.target, 1) if target.target else 0
    supp_pct = max(0.0, min(pct, 1) - food_pct)
    icon = {"met": ft.Icons.CHECK_CIRCLE_ROUNDED, "ok-limit": ft.Icons.CHECK_CIRCLE_ROUNDED, "over": ft.Icons.WARNING_AMBER_ROUNDED}.get(status)
    value = f"{fmt(tot.total[m.key])} of {fmt(target.target)} {m.unit}{' max' if m.limit else ''}"
    if not m.limit:
        value += f" · {round(pct * 100)}%"
    note = None
    if status == "over" and not m.limit:
        note = f"Above the {fmt(target.ul)} {m.unit} safe max{' from supplements' if m.ul_scope == 'supplement' else ''}"
    return cx.metric_row(m.label, value, food_pct, color, extra=supp_pct, note=note, note_color="#e08a2b",
                         key=f"micro:{m.key}", icon=icon, icon_color=th.ink(color) if icon else None, height=7)


def _micros(app: "App", t, tot) -> ft.Control:
    rows = _micro_rows(t, tot)
    scored = [r for r in rows if not r[0].limit]
    covered = sum(1 for _, _, pct, _ in scored if pct >= 1)
    over = [r for r in rows if r[3] == "over"]
    low = sorted([r for r in scored if r[2] < 1], key=lambda r: r[2])[:3]
    if not any(tot.total[m.key] for m, _, _, _ in rows):  # nothing eaten or taken yet: no wall of 0% bars
        return th.card(th.heading("Vitamins & minerals", icon=ft.Icons.SPA_OUTLINED),
                       th.muted("Log food or tick off a supplement and your vitamins and minerals show up here, with "
                                "foods to fill any gaps.", th.T.LABEL), spacing=10)
    gaps = {g.micro.key: g for g in app.svc.gaps(app.date, 3)}

    items: list[ft.Control] = []
    for m, target, pct, status in over + low:
        items.append(micro_row(m, target, pct, status, tot))
        g = gaps.get(m.key)
        if g and g.foods:
            names = list(dict.fromkeys(n.split(",")[0].lower() for n, _, _ in g.foods))  # "Salmon, Atlantic" ×2
            items.append(th.muted("Try: " + ", ".join(names), th.T.CAPTION))
    if not items:
        items.append(cx.note("Every vitamin and mineral is covered today.", "good"))

    def see_all(_):
        cx.info_sheet(app.page, "Vitamins & minerals",
                      th.muted("Solid bar = from food, lighter = from supplements. ✓ means covered; ⚠ means above the "
                               "safe maximum.", th.T.CAPTION),
                      *[micro_row(m, target, pct, status, tot) for m, target, pct, status in rows])

    return th.card(th.heading("Vitamins & minerals", f"{covered} of {len(scored)} covered", icon=ft.Icons.SPA_OUTLINED),
                   *items, ft.TextButton(f"See all {len(rows)}", icon=ft.Icons.LIST_ROUNDED, on_click=see_all), spacing=10)


# ---------- water ----------
def _water(app: "App", t, tot) -> ft.Control:
    total, target = tot.water_ml, t.water_ml
    pct = total / target if target else 0
    imperial = app.svc.imperial
    amounts = [(8, 237), (16, 473), (24, 710)] if imperial else [(250, 250), (500, 500), (750, 750)]
    glass_h = 100

    def add(ml, lbl):
        motion.haptic("light")
        app.store.add_water(app.date, ml)
        app.refresh("water", "summary", "tree")
        key = app.date
        app.toast(f"Added {lbl} of water", undo=lambda: app.store.undo_water(key))

    level_start = motion.start_value(f"water:{app.date}", min(pct, 1))
    level = ft.Container(gradient=ft.LinearGradient(begin=ft.Alignment.TOP_CENTER, end=ft.Alignment.BOTTOM_CENTER,
                                                    colors=["#7cc8f2", "#2f8fd6"]),
                         border_radius=16, left=0, right=0, bottom=0, height=glass_h * level_start,
                         animate=ft.Animation(800, ft.AnimationCurve.EASE_OUT_CUBIC))
    if abs(level_start - min(pct, 1)) > 0.001:
        motion.after(lambda: setattr(level, "height", glass_h * min(pct, 1)))
    glass = ft.Stack([
        ft.Container(bgcolor=ft.Colors.with_opacity(0.10, th.MACRO_COLORS["water"]), border_radius=16,
                     left=0, right=0, top=0, bottom=0),
        level,
        # the numbers sit on a soft pill so they stay readable as the water rises behind them
        ft.Container(ft.Container(ft.Column([th.display(app.svc.water_fmt(total), 24),
                                             th.muted(f"of {app.svc.water_fmt(target)} · {round(pct * 100)}%",
                                                      th.T.CAPTION)],
                                            spacing=0, tight=True, horizontal_alignment=ft.CrossAxisAlignment.CENTER),
                                  bgcolor=ft.Colors.with_opacity(0.78, ft.Colors.SURFACE_CONTAINER_LOWEST),
                                  border_radius=th.R.MD, padding=ft.Padding.symmetric(horizontal=14, vertical=4)),
                     alignment=ft.Alignment.TOP_CENTER, padding=ft.Padding.only(top=10), left=0, right=0, top=0, bottom=0),
    ], height=glass_h)
    unit = "oz" if imperial else "ml"
    buttons = [ft.FilledTonalButton(f"+{lbl}", on_click=lambda _, m=ml, lb=f"{lbl} {unit}": add(m, lb), expand=True,
                                    tooltip=f"Add {lbl} {unit}")
               for lbl, ml in amounts]
    w = t.water
    parts = [("Base for your body weight", w.base)]
    if w.training:
        parts.append(("Training day", w.training))
    if w.creatine:
        parts.append((f"Creatine ({fmt(w.creatine_g)} g a day{', loading' if w.creatine_g >= 15 else ''})", w.creatine))
    reason = " + ".join([app.svc.water_fmt(w.base)] + [f"{app.svc.water_fmt(v)} {lbl.split(' (')[0].lower()}"
                                                      for lbl, v in parts[1:]])

    def why(_):
        cx.info_sheet(app.page, "Your water target",
                      *[ft.Row([ft.Text(lbl, size=th.T.LABEL, expand=True), ft.Text(app.svc.water_fmt(v), size=th.T.LABEL)])
                        for lbl, v in parts],
                      th.muted("The base is 35 ml per kg of body weight. Training adds more by how hard you train, and "
                               "creatine pulls water into muscle, so it adds some too.", th.T.CAPTION),
                      *([th.muted(f"During exercise, drink about {'14–27 oz' if imperial else '400–800 ml'} an hour, "
                                  "more in the heat.", th.T.CAPTION)] if t.day_type == "training" else []))

    return th.card(th.heading("Water", ft.IconButton(ft.Icons.INFO_OUTLINE_ROUNDED, icon_size=18, tooltip="Why this much?",
                                                     on_click=why),
                              icon=ft.Icons.WATER_DROP_ROUNDED, icon_color=th.MACRO_COLORS["water"]),
                   glass, ft.Row(buttons, spacing=6), th.muted(reason if len(parts) > 1 else "", th.T.CAPTION)
                   if len(parts) > 1 else ft.Container(), spacing=10)


# ---------- supplements ----------
def _supp_checklist(app: "App") -> ft.Control:
    supps = [s for s in app.store.supplements() if s.active]
    taken = {(d["supp_id"], d["time"]) for d in app.store.doses(app.date)}
    doses = sorted(((s, t) for s in supps for t in s.times), key=lambda x: x[1])
    now = datetime.now().strftime("%H:%M")
    is_today = app.date == today_key()

    def toggle(s, time):
        motion.haptic("light")
        app.store.toggle_dose(app.date, s, time)
        app.refresh("supps", "tree", "micros")

    rows: list[ft.Control] = []
    for s, time in doses:
        done = (s.id, time) in taken
        due = is_today and not done and time <= now
        rows.append(ft.Container(ft.Row([
            ft.Icon(ft.Icons.CHECK_CIRCLE_ROUNDED if done else ft.Icons.RADIO_BUTTON_UNCHECKED_ROUNDED, size=24,
                    color=th.ACCENT if done else ft.Colors.OUTLINE),
            ft.Column([ft.Text(s.name, size=th.T.BODY - 1, max_lines=1, overflow=ft.TextOverflow.ELLIPSIS,
                               font_family=th.FONT_SEMI, color=th.MUTED if done else None),
                       th.muted(f"{time} · {s.dose_label}{' · with food' if s.with_food else ''}", th.T.CAPTION,
                                max_lines=1, overflow=ft.TextOverflow.ELLIPSIS)], spacing=0, expand=True),
            *([th.chip("Due", "#e08a2b")] if due else [th.muted("Taken", th.T.CAPTION)] if done else []),
        ], spacing=10, vertical_alignment=ft.CrossAxisAlignment.CENTER),
            padding=ft.Padding.symmetric(horizontal=6, vertical=8), border_radius=th.R.MD, ink=True,
            on_click=lambda _, s=s, t=time: toggle(s, t)))
    done_count = sum(1 for s, t in doses if (s.id, t) in taken)
    if not doses:
        return th.card(th.heading("Supplements", icon=ft.Icons.MEDICATION_ROUNDED),
                       cx.empty_state(ft.Icons.MEDICATION_OUTLINED, "Add what you take and it counts toward your "
                                      "vitamins and minerals, with reminders at the right time.",
                                      ft.FilledTonalButton("Add your stack", icon=ft.Icons.ADD_ROUNDED, on_click=lambda _: app.go("supps"))))
    due_now = [(s, t) for s, t in doses if is_today and (s.id, t) not in taken and t <= now]

    def take_all(_):
        motion.haptic("light")
        for s, t in due_now:
            app.store.mark_dose(app.date, s, t)
        app.refresh("supps", "tree", "micros")
        app.toast(f"Marked {len(due_now)} doses as taken",
                  undo=lambda: [app.store.toggle_dose(key, s, t) for s, t in due_now])

    key = app.date
    take_all = ft.TextButton(f"Take all {len(due_now)} due", icon=ft.Icons.DONE_ALL_ROUNDED, on_click=take_all) \
        if len(due_now) >= 2 else None
    return th.card(
        th.heading("Supplements", take_all or f"{done_count} of {len(doses)} taken", icon=ft.Icons.MEDICATION_ROUNDED),
        th.bar(done_count / len(doses), th.ACCENT, height=6, key=f"supps:{app.date}"),
        ft.Column(rows, spacing=0), spacing=6)


# ---------- weight ----------
def _weigh_in(app: "App") -> ft.Control:
    imperial = app.svc.imperial
    field = th.num_field("Weight", None, suffix="lb" if imperial else "kg", expand=True,
                         hint_text="Morning, before eating")

    def save(_):
        v = th.parse_num(field.value)
        kg = v / 2.20462 if imperial else v
        if not 30 <= kg <= 300:
            field.error = "Check the number"
            app.page.update()
            return
        app.svc.log_weight(app.date, round(kg, 2))
        motion.haptic("light")
        app.render()
        app.toast("Weight logged. Your trend is in Progress → Trends.")

    field.on_submit = save
    def skip(_):
        app.store.set("weighin_skip", app.date)
        app.render()

    title = "Morning weigh-in" if datetime.now().hour < 12 else "Weigh-in"
    return th.card(th.heading(title, ft.TextButton("Not today", on_click=skip),
                              icon=ft.Icons.MONITOR_WEIGHT_OUTLINED),
                   th.muted("A few weigh-ins a week let Sapling learn your real daily burn.", th.T.CAPTION),
                   ft.Row([field, ft.FilledTonalButton("Log", on_click=save)], spacing=8), spacing=10)
