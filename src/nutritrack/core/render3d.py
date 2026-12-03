"""A tiny low-poly 3D renderer for the garden trees (pure Python + Pillow, so it runs on desktop and phones).

Each tree is a real 3D mesh: jittered icosphere canopy clusters, tapered trunks, stacked cones for pines, blossoms or
fruit, all sitting on a floating grass island. Faces are flat-shaded (key light + sky fill) and painted back to front,
supersampled for smooth edges. Rotating the camera gives the turntable you can drag on the Today screen.
"""
from __future__ import annotations

import io
import math
import random
from functools import lru_cache

Vec = tuple[float, float, float]
Face = tuple[Vec, Vec, Vec, tuple[int, int, int]]


# ---------- vector helpers ----------
def _sub(a: Vec, b: Vec) -> Vec: return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def _add(a: Vec, b: Vec) -> Vec: return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def _mul(a: Vec, k: float) -> Vec: return (a[0] * k, a[1] * k, a[2] * k)
def _dot(a: Vec, b: Vec) -> float: return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def _cross(a: Vec, b: Vec) -> Vec: return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def _norm(a: Vec) -> Vec:
    n = math.sqrt(_dot(a, a)) or 1.0
    return (a[0] / n, a[1] / n, a[2] / n)


def _hex(c: str) -> tuple[int, int, int]:
    c = c.lstrip("#")
    return int(c[0:2], 16), int(c[2:4], 16), int(c[4:6], 16)


def _vary(rgb: tuple[int, int, int], rnd: random.Random, amt: float = 0.08) -> tuple[int, int, int]:
    k = 1 + rnd.uniform(-amt, amt)
    return tuple(max(0, min(255, int(v * k))) for v in rgb)  # type: ignore[return-value]


def _outward(face: tuple[Vec, Vec, Vec], center: Vec) -> tuple[Vec, Vec, Vec]:
    a, b, c = face
    n = _cross(_sub(b, a), _sub(c, a))
    centroid = _mul(_add(_add(a, b), c), 1 / 3)
    return (a, c, b) if _dot(n, _sub(centroid, center)) < 0 else (a, b, c)


# ---------- primitives ----------
def _icosphere(center: Vec, radius: Vec, color, rnd: random.Random, subdiv: int = 1, jitter: float = 0.12) -> list[Face]:
    t = (1 + math.sqrt(5)) / 2
    verts = [_norm(v) for v in [(-1, t, 0), (1, t, 0), (-1, -t, 0), (1, -t, 0), (0, -1, t), (0, 1, t), (0, -1, -t),
                                (0, 1, -t), (t, 0, -1), (t, 0, 1), (-t, 0, -1), (-t, 0, 1)]]
    faces = [(0, 11, 5), (0, 5, 1), (0, 1, 7), (0, 7, 10), (0, 10, 11), (1, 5, 9), (5, 11, 4), (11, 10, 2), (10, 7, 6),
             (7, 1, 8), (3, 9, 4), (3, 4, 2), (3, 2, 6), (3, 6, 8), (3, 8, 9), (4, 9, 5), (2, 4, 11), (6, 2, 10),
             (8, 6, 7), (9, 8, 1)]
    for _ in range(subdiv):
        cache: dict[tuple[int, int], int] = {}

        def mid(i: int, j: int, cache: dict = cache) -> int:
            key = (min(i, j), max(i, j))
            if key not in cache:
                verts.append(_norm(_mul(_add(verts[i], verts[j]), 0.5)))
                cache[key] = len(verts) - 1
            return cache[key]

        faces = [f for a, b, c in faces for f in ((a, mid(a, b), mid(a, c)), (b, mid(b, c), mid(a, b)),
                                                    (c, mid(a, c), mid(b, c)), (mid(a, b), mid(b, c), mid(a, c)))]
    pts = []
    for v in verts:
        k = 1 + rnd.uniform(-jitter, jitter)
        pts.append((center[0] + v[0] * radius[0] * k, center[1] + v[1] * radius[1] * k, center[2] + v[2] * radius[2] * k))
    return [(*_outward((pts[a], pts[b], pts[c]), center), _vary(color, rnd)) for a, b, c in faces]


def _frustum(y0: float, y1: float, r0: float, r1: float, color, rnd, sides: int = 7, x: float = 0, z: float = 0,
             bands: list[tuple[float, float]] | None = None, band_color=None) -> list[Face]:
    out: list[Face] = []
    for i in range(sides):
        a0, a1 = 2 * math.pi * i / sides, 2 * math.pi * (i + 1) / sides
        p = lambda r, a, y: (x + r * math.cos(a), y, z + r * math.sin(a))  # noqa: E731
        q = [p(r0, a0, y0), p(r0, a1, y0), p(r1, a1, y1), p(r1, a0, y1)]
        center = (x, (y0 + y1) / 2, z)
        col = _vary(color, rnd, 0.05)
        out += [(*_outward((q[0], q[1], q[2]), center), col), (*_outward((q[0], q[2], q[3]), center), col)]
        if bands:  # dark birch marks: small quads just outside the bark
            for by, bh in bands:
                yb0, yb1 = y0 + (y1 - y0) * by, y0 + (y1 - y0) * (by + bh)
                rb0 = r0 + (r1 - r0) * by + 0.004
                rb1 = r0 + (r1 - r0) * (by + bh) + 0.004
                if rnd.random() < 0.6:
                    b = [p(rb0, a0, yb0), p(rb0, a1, yb0), p(rb1, a1, yb1), p(rb1, a0, yb1)]
                    out += [(*_outward((b[0], b[1], b[2]), center), band_color),
                            (*_outward((b[0], b[2], b[3]), center), band_color)]
    return out


def _limb(p0: Vec, p1: Vec, r0: float, r1: float, color, rnd, sides: int = 5) -> list[Face]:
    """A tapered cylinder between two arbitrary points (branches)."""
    axis = _norm(_sub(p1, p0))
    ref = (0.0, 1.0, 0.0) if abs(axis[1]) < 0.9 else (1.0, 0.0, 0.0)
    u = _norm(_cross(axis, ref))
    v = _cross(axis, u)
    center = _mul(_add(p0, p1), 0.5)
    out: list[Face] = []
    for i in range(sides):
        a0, a1 = 2 * math.pi * i / sides, 2 * math.pi * (i + 1) / sides
        ring = lambda c, r, a: _add(c, _add(_mul(u, r * math.cos(a)), _mul(v, r * math.sin(a))))  # noqa: E731
        q = [ring(p0, r0, a0), ring(p0, r0, a1), ring(p1, r1, a1), ring(p1, r1, a0)]
        col = _vary(color, rnd, 0.05)
        out += [(*_outward((q[0], q[1], q[2]), center), col), (*_outward((q[0], q[2], q[3]), center), col)]
    return out


def transform(faces: list[Face], scale: float = 1.0, offset: Vec = (0.0, 0.0, 0.0)) -> list[Face]:
    s_, (ox, oy, oz) = scale, offset
    f = lambda p: (p[0] * s_ + ox, p[1] * s_ + oy, p[2] * s_ + oz)  # noqa: E731
    return [(f(a), f(b), f(c), col) for a, b, c, col in faces]


def _cone(y0: float, height: float, radius: float, color, rnd, sides: int = 8) -> list[Face]:
    apex = (0.0, y0 + height, 0.0)
    center = (0.0, y0 + height * 0.3, 0.0)
    out: list[Face] = []
    for i in range(sides):
        a0, a1 = 2 * math.pi * i / sides, 2 * math.pi * (i + 1) / sides
        r0, r1 = radius * (1 + rnd.uniform(-0.06, 0.06)), radius * (1 + rnd.uniform(-0.06, 0.06))
        p0, p1 = (r0 * math.cos(a0), y0, r0 * math.sin(a0)), (r1 * math.cos(a1), y0, r1 * math.sin(a1))
        out.append((*_outward((p0, p1, apex), center), _vary(color, rnd, 0.07)))
        out.append((*_outward((p0, p1, (0.0, y0 - height * 0.08, 0.0)), center), _vary(color, rnd, 0.1)))
    return out


GRASS = {"spring": "#78c95f", "summer": "#6dbb5a", "autumn": "#a7b24c", "winter": "#eef3f7"}
FLOWERS = ["#ffd34d", "#ff8fb3", "#ffffff", "#b39dff"]


def _island(rnd: random.Random, radius: float = 0.78, season: str = "summer") -> list[Face]:
    """A floating grass island with a rocky underside; the grass follows the season."""
    sides, out = 9, []
    rim = []
    for i in range(sides):
        a = 2 * math.pi * i / sides
        r = radius * (1 + rnd.uniform(-0.05, 0.05))
        rim.append((r * math.cos(a), rnd.uniform(-0.015, 0.015), r * math.sin(a)))
    top_c = (0.0, 0.02, 0.0)
    grass, dirt, rock = _hex(GRASS.get(season, GRASS["summer"])), _hex("#8a6142"), _hex("#6e5a4b")
    for i in range(sides):
        a, b = rim[i], rim[(i + 1) % sides]
        out.append((*_outward((top_c, a, b), (0, -1, 0)), _vary(grass, rnd, 0.06)))
        lip_a, lip_b = (a[0] * 0.98, a[1] - 0.12, a[2] * 0.98), (b[0] * 0.98, b[1] - 0.12, b[2] * 0.98)
        out += [(*_outward((a, b, lip_b), (0, 0, 0)), _vary(dirt, rnd)), (*_outward((a, lip_b, lip_a), (0, 0, 0)), _vary(dirt, rnd))]
        tip = (rnd.uniform(-0.06, 0.06), -0.5, rnd.uniform(-0.06, 0.06))
        out.append((*_outward((lip_a, lip_b, tip), (0, -0.2, 0)), _vary(rock, rnd, 0.12)))
    for _ in range(5):  # little pebbles and tufts
        ang, d = rnd.uniform(0, 2 * math.pi), rnd.uniform(0.45, 0.8) * radius
        out += _icosphere((d * math.cos(ang), 0.03, d * math.sin(ang)), (0.06, 0.035, 0.06), _hex("#9aa59a"), rnd, 0, 0.2)
    out += _ground_details(rnd, radius * 0.85, season)
    return out


def _ground_details(rnd: random.Random, radius: float, season: str, count: int = 9) -> list[Face]:
    """Spring flowers, autumn leaf litter, winter snow lumps."""
    out: list[Face] = []
    for _ in range(count if season != "summer" else 0):
        ang, d = rnd.uniform(0, 2 * math.pi), rnd.uniform(0.3, 1.0) * radius
        x, z = d * math.cos(ang), d * math.sin(ang)
        if season == "spring":
            out += _icosphere((x, 0.04, z), (0.035, 0.03, 0.035), _hex(rnd.choice(FLOWERS)), rnd, 0, 0.1)
        elif season == "autumn":
            out += _icosphere((x, 0.02, z), (0.06, 0.012, 0.04), _hex(rnd.choice(["#d9822b", "#c9452c", "#e6b43a"])), rnd, 0, 0.2)
        elif season == "winter":
            out += _icosphere((x, 0.02, z), (0.08, 0.035, 0.08), _hex("#ffffff"), rnd, 0, 0.2)
    return out


# ---------- tree models ----------
SPECIES_COLORS = {
    "oak": ("#3f9a52", "#7a5232", None),
    "pine": ("#2f7a52", "#6b4a2e", None),
    "cherry": ("#f4a6c6", "#6e4434", "#ffffff"),
    "maple": ("#e8823a", "#6b4430", None),
    "birch": ("#a3cf5c", "#ece7da", None),
    "golden": ("#f2c94c", "#7a5a2a", "#fff3b0"),
    "jacaranda": ("#9b7fe0", "#5e4636", "#e3d6ff"),
    "ginkgo": ("#e8d35a", "#6e5a3a", None),
}
FRUIT = "#e5484d"
AUTUMN_LEAF = {"oak": "#d98a2e", "cherry": "#e0663f", "maple": "#c43d2a", "birch": "#e8c23a"}
SPRING_LEAF = {"oak": "#6cc35a", "maple": "#7cc464", "birch": "#b5dc6a"}
EVERGREEN = {"pine", "golden"}
SEASONS = ("spring", "summer", "autumn", "winter")


def season_for(month: int, hemisphere: str = "north") -> str:
    """Meteorological seasons; southern hemisphere is shifted six months."""
    if hemisphere == "off":
        return "summer"
    m = month if hemisphere != "south" else (month + 5) % 12 + 1
    return {12: "winter", 1: "winter", 2: "winter", 3: "spring", 4: "spring", 5: "spring",
            6: "summer", 7: "summer", 8: "summer"}.get(m, "autumn")


def tree_mesh(species: str, stage: int, season: str = "summer", island: bool = True, detail: int = 1) -> list[Face]:
    rnd = random.Random(f"{species}-{stage}")
    leaf_hex, trunk_hex, bloom_hex = SPECIES_COLORS.get(species, SPECIES_COLORS["oak"])
    if season == "autumn":
        leaf_hex = AUTUMN_LEAF.get(species, leaf_hex)
    elif season == "spring":
        leaf_hex = SPRING_LEAF.get(species, leaf_hex)
    leaf, trunk = _hex(leaf_hex), _hex(trunk_hex)
    bare = season == "winter" and species not in EVERGREEN and stage >= 2
    faces = _island(rnd, season=season) if island else []
    if stage == 0:  # a mound with a seed
        faces += _icosphere((0, 0.02, 0), (0.22, 0.1, 0.22), _hex("#8a6142"), rnd, 1, 0.1)
        faces += _icosphere((0.02, 0.12, 0.0), (0.06, 0.045, 0.05), _hex("#5c3b22"), rnd, 0, 0.05)
        return faces
    if stage == 1:  # sprout
        faces += _icosphere((0, 0.0, 0), (0.16, 0.06, 0.16), _hex("#8a6142"), rnd, 1, 0.1)
        faces += _frustum(0.0, 0.42, 0.03, 0.02, _hex("#4f8a3c"), rnd, 6)
        faces += _icosphere((-0.11, 0.42, 0.0), (0.13, 0.035, 0.07), _hex("#78c257"), rnd, 1, 0.05)
        faces += _icosphere((0.11, 0.47, 0.01), (0.13, 0.035, 0.07), _hex("#62ad46"), rnd, 1, 0.05)
        return faces
    # Each stage has its own silhouette: a thin sapling with one small crown, a young tree, a broad mighty tree and a
    # flourishing tree with flowers at its feet, so growth is visible at a glance (not just a slightly bigger tree).
    h = {2: 0.46, 3: 0.62, 4: 0.86, 5: 0.94}[stage]
    r = {2: 0.2, 3: 0.4, 4: 0.6, 5: 0.7}[stage]
    tw = {2: 0.035, 3: 0.075, 4: 0.12, 5: 0.135}[stage]
    if stage == 5 and island:  # wildflowers around the base
        for _ in range(16):
            ang, d = rnd.uniform(0, 2 * math.pi), rnd.uniform(0.32, 0.62)
            col = _hex(rnd.choice(["#f2c94c", "#ffffff", "#eb7fb0", "#b48ef0"]))
            faces += _icosphere((math.cos(ang) * d, 0.035, math.sin(ang) * d), (0.035, 0.02, 0.035), col, rnd, 0, 0.1)
    if species == "pine":
        faces += _frustum(0.0, h * 0.5, tw, tw * 0.7, trunk, rnd, 6)
        tiers = {2: 1, 3: 2, 4: 3, 5: 4}[stage]
        tier_h, step = r * 1.0, r * 0.5
        cones = []
        for i in range(tiers):
            y = h * 0.3 + i * step
            rad = r * (1.05 - i * 0.2)
            faces += _cone(y, tier_h, rad, leaf, rnd, 9 if detail else 6)
            cones.append((y, tier_h, rad))
        top = None
    else:
        bands = [(0.12, 0.05), (0.3, 0.04), (0.5, 0.05), (0.7, 0.04)] if species == "birch" else None
        faces += _frustum(0.0, h, tw, tw * 0.55, trunk, rnd, 7, bands=bands, band_color=_hex("#2f2f2f"))
        # two little branches
        for side in (-1, 1):
            if stage >= 3:
                bx = side * r * 0.35
                faces += _frustum(h * 0.55, h * 0.85, tw * 0.4, tw * 0.25, trunk, rnd, 5, x=bx * 0.5)
        stretch = 1.35 if species == "birch" else 1.0
        if bare:  # winter: bare branches with a little snow on them
            for k in range(5 if stage >= 3 else 3):
                ang = k * 2 * math.pi / (5 if stage >= 3 else 3) + rnd.uniform(-0.3, 0.3)
                base = (0.0, h * rnd.uniform(0.7, 0.95), 0.0)
                tip = (math.cos(ang) * r * 0.9, h + r * rnd.uniform(0.5, 1.0), math.sin(ang) * r * 0.9)
                faces += _limb(base, tip, tw * 0.45, tw * 0.15, trunk, rnd)
                mid = _mul(_add(base, tip), 0.5)
                twig = (mid[0] + math.cos(ang + 1.2) * r * 0.35, mid[1] + r * 0.4, mid[2] + math.sin(ang + 1.2) * r * 0.35)
                faces += _limb(mid, twig, tw * 0.2, tw * 0.08, trunk, rnd, 4)
                faces += _icosphere(tip, (0.05, 0.03, 0.05), _hex("#ffffff"), rnd, 0, 0.1)
            return faces
        sides = {2: 0, 3: 2, 4: 4, 5: 5}[stage]
        clusters = [(0, h + r * 0.55, 0, 1.0)] + [
            (math.cos(a) * r * 0.62, h + r * 0.25 + rnd.uniform(-0.05, 0.08), math.sin(a) * r * 0.62, 0.72)
            for a in [rnd.uniform(0, 2 * math.pi) + k * 2 * math.pi / max(sides, 1) for k in range(sides)]]
        for cx, cy, cz, k in clusters:
            rr = r * k
            faces += _icosphere((cx, cy, cz), (rr * 0.78, rr * 0.7 * stretch, rr * 0.78), leaf, rnd, detail, 0.14)
        top = h + r * 1.3
        if season == "autumn" and stage >= 2:  # leaves drifting down around the tree
            for _ in range(10):
                ang, d = rnd.uniform(0, 2 * math.pi), rnd.uniform(0.35, 0.85)
                y = rnd.uniform(0.15, h + r * 0.4)
                faces += _icosphere((math.cos(ang) * d, y, math.sin(ang) * d), (0.04, 0.012, 0.03), _vary(leaf, rnd, 0.15), rnd, 0, 0.3)
    if stage == 5 and species == "pine":  # pinecones / berries sitting on the cone surfaces
        for _ in range(10):
            y0, th, rad = cones[rnd.randrange(len(cones))]
            f = rnd.uniform(0.05, 0.5)
            ang = rnd.uniform(0, 2 * math.pi)
            rr = rad * (1 - f) * 0.92
            faces += _icosphere((math.cos(ang) * rr, y0 + th * f, math.sin(ang) * rr), (0.05, 0.05, 0.05), _hex(FRUIT), rnd, 0, 0.05)
    elif (stage == 5 or (season == "spring" and species == "cherry" and stage >= 3)) and not bare:  # blossoms or fruit
        deco = _hex(bloom_hex or FRUIT)
        for _ in range(14 if bloom_hex else 9):
            ang, el = rnd.uniform(0, 2 * math.pi), rnd.uniform(-0.2, 1.0)
            d = r * 0.82
            p = (math.cos(ang) * d * math.cos(el * 0.8), (top - r * 0.7) + math.sin(el) * r * 0.55, math.sin(ang) * d * math.cos(el * 0.8))
            s = 0.045 if bloom_hex else 0.055
            faces += _icosphere(p, (s, s, s), deco, rnd, 0, 0.05)
    return faces


# ---------- rendering ----------
LIGHT = _norm((-0.55, 0.8, 0.45))  # key light: upper left, toward the viewer
SKY = (0.9, 0.95, 1.05)


def render(faces: list[Face], angle_deg: float = 30.0, size: int = 256, elevation_deg: float = 22.0,
           supersample: int = 3, shadow: bool = True, snow: bool = False, height: int | None = None,
           zoom: float = 0.385, center_y: float = 0.72, camera_dist: float | None = None,
           fog: tuple[float, float, tuple[int, int, int]] | None = None,
           sky: tuple[tuple[int, int, int], tuple[int, int, int]] | None = None, celestial: str | None = None) -> bytes:
    """Orthographic by default (single trees); with `camera_dist`, a perspective camera that far from the centre.
    `fog` = (start, end, colour) fades distant faces toward the horizon; `sky` = (top, horizon) paints a backdrop;
    `celestial` ("sun" or "moon") adds a glowing disc in that sky which moves as the camera turns."""
    from PIL import Image, ImageDraw, ImageFilter

    w_px, h_px = size, height or size
    ss = w_px * supersample
    ss_h = h_px * supersample
    ay, ax = math.radians(angle_deg), math.radians(elevation_deg)
    cy_, sy_, cx_, sx_ = math.cos(ay), math.sin(ay), math.cos(ax), math.sin(ax)

    def xf(v: Vec) -> Vec:
        x, y, z = v
        x, z = x * cy_ + z * sy_, -x * sy_ + z * cy_          # turntable (around Y)
        y, z = y * cx_ - z * sx_, y * sx_ + z * cx_          # look down a little (around X)
        return x, y, z

    scale = min(ss, ss_h) * zoom
    ox, oy = ss / 2, ss_h * center_y
    tris = []
    white = (250, 252, 255)
    D = camera_dist
    for a, b, c, col in faces:
        ta, tb, tc = xf(a), xf(b), xf(c)
        n = _norm(_cross(_sub(tb, ta), _sub(tc, ta)))
        if D is None:
            if n[2] <= 0:   # facing away from the camera
                continue
        else:
            cen = _mul(_add(_add(ta, tb), tc), 1 / 3)
            if cen[2] > D - 0.3 or _dot(n, (-cen[0], -cen[1], D - cen[2])) <= 0:  # behind or facing away
                continue
        if snow and not (col[2] > col[0] + 40 and col[2] > col[1]):  # snow settles on surfaces that face up (not water)
            up = _norm(_cross(_sub(b, a), _sub(c, a)))[1]
            if up > 0.55:
                t = min(1.0, (up - 0.55) / 0.3) * 0.85
                col = tuple(int(col[i] * (1 - t) + white[i] * t) for i in range(3))
        diff = max(0.0, _dot(n, LIGHT))
        skylight = 0.5 + 0.5 * n[1]
        k = 0.42 + 0.62 * diff
        rgb = tuple(max(0, min(255, int(col[i] * k * (0.92 + 0.08 * skylight * SKY[i])))) for i in range(3))
        depth = (ta[2] + tb[2] + tc[2]) / 3
        if D is None:
            pts = [(ox + p[0] * scale, oy - p[1] * scale) for p in (ta, tb, tc)]
        else:
            pts = [(ox + p[0] * scale * D / (D - p[2]), oy - p[1] * scale * D / (D - p[2])) for p in (ta, tb, tc)]
            if fog:
                dist = D - depth
                t = max(0.0, min(1.0, (dist - fog[0]) / (fog[1] - fog[0]))) * 0.9
                rgb = tuple(int(rgb[i] * (1 - t) + fog[2][i] * t) for i in range(3))
        tris.append((depth, pts, rgb))
    tris.sort(key=lambda t: t[0])

    img = Image.new("RGBA", (ss, ss_h), (0, 0, 0, 0))
    if sky:  # vertical gradient backdrop, top colour to horizon colour
        top, hor = sky
        grad = Image.new("RGBA", (1, ss_h))
        for yy in range(ss_h):
            t = min(1.0, yy / (ss_h * 0.55))
            grad.putpixel((0, yy), tuple(int(top[i] * (1 - t) + hor[i] * t) for i in range(3)) + (255,))
        img = grad.resize((ss, ss_h))
        if celestial:
            img = _celestial(img, celestial, angle_deg, ss, ss_h)
    if shadow:  # soft contact shadow beneath the floating island
        sh = Image.new("RGBA", (ss, ss_h), (0, 0, 0, 0))
        ImageDraw.Draw(sh).ellipse([ox - scale * 0.8, oy + scale * 0.62, ox + scale * 0.8, oy + scale * 0.8], fill=(0, 0, 0, 70))
        img = Image.alpha_composite(img, sh.filter(ImageFilter.GaussianBlur(ss * 0.02)))
    draw = ImageDraw.Draw(img)
    for _, pts, rgb in tris:
        draw.polygon(pts, fill=(*rgb, 255), outline=(*rgb, 255))
    img = img.resize((w_px, h_px), Image.LANCZOS)
    # Flat-shaded low-poly art has few colours: a 128-colour palette is visually identical and 4-5x smaller to send.
    img = img.quantize(colors=128, method=Image.Quantize.FASTOCTREE, dither=Image.Dither.NONE)
    buf = io.BytesIO()
    img.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def _celestial(img, kind: str, angle_deg: float, w: int, h: int):
    """A sun (with a soft glow and rays) or a moon, painted into the sky backdrop. It sits in one direction of the
    world, so it slides across the sky as you orbit the valley, and is hidden when you face away from it."""
    from PIL import Image, ImageDraw, ImageFilter
    rel = math.radians((angle_deg - 35) % 360)
    if math.cos(rel) < 0.15:
        return img
    cx, cy, r = w * (0.5 + 0.62 * math.sin(rel)), h * 0.085, w * 0.04
    glow = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    g = ImageDraw.Draw(glow)
    if kind == "sun":
        for k, a in ((5.0, 40), (3.4, 70), (2.2, 110)):
            g.ellipse([cx - r * k, cy - r * k, cx + r * k, cy + r * k], fill=(255, 236, 160, a))
        glow = glow.filter(ImageFilter.GaussianBlur(r * 0.9))
        img = Image.alpha_composite(img, glow)
        d = ImageDraw.Draw(img)
        for i in range(12):  # rays
            a = i * math.pi / 6
            d.line([cx + math.cos(a) * r * 1.35, cy + math.sin(a) * r * 1.35, cx + math.cos(a) * r * 2.0,
                    cy + math.sin(a) * r * 2.0], fill=(255, 226, 120, 230), width=max(2, int(r * 0.16)))
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(255, 241, 170, 255))
        d.ellipse([cx - r * 0.75, cy - r * 0.75, cx + r * 0.75, cy + r * 0.75], fill=(255, 250, 215, 255))
    else:  # moon
        g.ellipse([cx - r * 3, cy - r * 3, cx + r * 3, cy + r * 3], fill=(230, 230, 255, 60))
        img = Image.alpha_composite(img, glow.filter(ImageFilter.GaussianBlur(r)))
        d = ImageDraw.Draw(img)
        d.ellipse([cx - r, cy - r, cx + r, cy + r], fill=(245, 243, 225, 255))
        for ox, oy, rr in ((-0.3, -0.2, 0.22), (0.25, 0.3, 0.16), (0.1, -0.45, 0.1)):  # craters
            d.ellipse([cx + ox * r - rr * r, cy + oy * r - rr * r, cx + ox * r + rr * r, cy + oy * r + rr * r],
                      fill=(222, 219, 200, 255))
    return img


def _tree_decor(faces: list[Face], species: str, stage: int, decor: tuple[str, ...], rnd: random.Random) -> list[Face]:
    """Holiday dressing on a single tree: fairy lights / baubles and a star at Christmas, lanterns at Lunar New Year."""
    if stage < 2 or not decor:
        return faces
    h = {2: 0.46, 3: 0.62, 4: 0.86, 5: 0.94}[stage]
    r = {2: 0.2, 3: 0.4, 4: 0.6, 5: 0.7}[stage]
    top = h + r * (1.6 if species == "pine" else 1.15)
    out = list(faces)
    if "lights" in decor:
        cols = ["#ff4d4d", "#ffd84d", "#4dd2ff", "#ff8de0", "#7dff7a"]
        for k in range(8 + stage * 3):
            ang = k * 2.4
            f = 0.15 + 0.8 * (k / (8 + stage * 3))
            y = h * 0.6 + (top - h * 0.6) * f
            rad = r * (1.05 - f * 0.75) * (0.95 if species == "pine" else 0.85)
            out += _icosphere((math.cos(ang) * rad, y, math.sin(ang) * rad), (0.035, 0.035, 0.035),
                              _hex(cols[k % len(cols)]), rnd, 0, 0.0)
    if "star" in decor:
        out += _icosphere((0, top + 0.06, 0), (0.07, 0.07, 0.03), _hex("#ffd84d"), rnd, 0, 0.35)
    if "red_lanterns" in decor:
        for k in range(3):
            ang = k * 2.1 + 0.4
            out += _icosphere((math.cos(ang) * r * 0.9, h + r * 0.1, math.sin(ang) * r * 0.9), (0.05, 0.065, 0.05),
                              _hex("#e63946"), rnd, 0, 0.0)
    return out


@lru_cache(maxsize=512)
def tree_png(species: str, stage: int, angle: int = 30, size: int = 256, season: str = "summer",
             decor: tuple[str, ...] = ()) -> bytes:
    faces = _tree_decor(tree_mesh(species, stage, season), species, stage, decor, random.Random(f"{species}{stage}d"))
    if decor:
        faces += _island_decor(decor, season, random.Random(f"isl-{species}-{stage}"))
    return render(faces, angle_deg=angle, size=size, snow=season == "winter")


def _island_decor(decor: tuple[str, ...], season: str, rnd: random.Random) -> list[Face]:
    """Small seasonal and holiday touches on a single tree's island."""
    out: list[Face] = []

    def spot(lo=0.3, hi=0.62):
        a, d = rnd.uniform(0, 2 * math.pi), rnd.uniform(lo, hi)
        return math.cos(a) * d, math.sin(a) * d

    if "presents" in decor:
        for col in ("#d62828", "#2a9d8f", "#f4a261"):
            x, z = spot(0.28, 0.45)
            out += _box(x, 0.0, z, 0.13, 0.11, 0.13, _hex(col), rnd, rnd.uniform(0, 1))
            out += _box(x, 0.11, z, 0.14, 0.015, 0.03, _hex("#ffd84d"), rnd)
    if "eggs" in decor:
        for col in ("#ff9ec7", "#9ad0ff", "#ffe066", "#b6f09c", "#c9a7ff"):
            x, z = spot()
            out += _icosphere((x, 0.05, z), (0.035, 0.05, 0.035), _hex(col), rnd, 1, 0.0)
    if "pumpkins" in decor:
        for _ in range(2):
            x, z = spot()
            out += _icosphere((x, 0.05, z), (0.09, 0.06, 0.09), _hex("#f77f00"), rnd, 1, 0.08)
            out += _frustum(0.1, 0.15, 0.012, 0.008, _hex("#4f772d"), rnd, 4, x=x, z=z)
    if "blooms" in decor:
        for _ in range(10):
            x, z = spot(0.25, 0.65)
            out += _frustum(0.0, 0.07, 0.008, 0.006, _hex("#4f8a3c"), rnd, 3, x=x, z=z)
            out += _icosphere((x, 0.08, z), (0.03, 0.02, 0.03), _hex(rnd.choice(["#ffd84d", "#ff8de0", "#ffffff", "#b48ef0"])),
                              rnd, 0, 0.1)
    if "clover" in decor:
        for _ in range(6):
            x, z = spot()
            for k in range(3):
                a = k * 2.09
                out += _icosphere((x + math.cos(a) * 0.025, 0.03, z + math.sin(a) * 0.025), (0.025, 0.008, 0.025),
                                  _hex("#2e9e4f"), rnd, 0, 0.05)
    if "leaf_litter" in decor:
        for _ in range(14):
            x, z = spot(0.2, 0.68)
            out += _icosphere((x, 0.012, z), (0.04, 0.006, 0.03), _hex(rnd.choice(["#d9822b", "#c0392b", "#e8b43a"])),
                              rnd, 0, 0.2)
    return out


# ---------- the whole forest: a valley ----------
SKIES = {  # (top, horizon) per season
    "spring": ((132, 190, 238), (226, 240, 236)),
    "summer": ((118, 182, 236), (222, 238, 240)),
    "autumn": ((150, 184, 222), (240, 228, 210)),
    "winter": ((176, 196, 220), (236, 241, 246)),
}
WATER = {"winter": "#8fc3e2"}


def _noise(x: float, z: float) -> float:
    """Cheap smooth pseudo-noise for gently rolling ground."""
    return (math.sin(x * 0.9 + z * 0.4) * 0.5 + math.sin(x * 0.37 - z * 0.83 + 1.7) * 0.35
            + math.sin(x * 1.9 + z * 1.3 + 0.6) * 0.15)


def _path_x(z: float) -> float:
    return 1.6 * math.sin(z * 0.32 + 0.6)


def _ground(x: float, z: float) -> float:
    dx = x - _path_x(z)
    hills = 0.85 * (1 - math.exp(-dx * dx / (2 * 3.2 ** 2)))        # gentle valley sides rising from the stream
    far = max(0.0, math.hypot(x, z) - 11.0) * 0.25                     # the land rises softly toward the mountains
    bumps = 0.16 * _noise(x, z) * min(1.0, abs(dx) / 1.2)              # keep the stream bed itself level
    return hills + far + bumps - 0.12 * math.exp(-dx * dx / 0.15)


def _box(cx: float, y0: float, cz: float, w: float, h: float, d: float, color, rnd, yaw: float = 0.0) -> list[Face]:
    """An axis-aligned box (optionally turned by `yaw` radians), built from a 4-sided frustum."""
    faces = _frustum(0.0, h, 0.70710678, 0.70710678, color, rnd, 4)
    c, s_ = math.cos(yaw + math.pi / 4), math.sin(yaw + math.pi / 4)
    out = []
    for f in faces:
        pts = []
        for x, y, z in f[:3]:
            x, z = x * w, z * d
            pts.append((cx + x * c - z * s_, y0 + y, cz + x * s_ + z * c))
        out.append((*pts, f[3]))
    return out


def _decor(extras: tuple[str, ...], season: str, rnd: random.Random) -> list[Face]:
    """Rewards that appear in the valley as you keep going (see core.garden.REWARDS)."""
    faces: list[Face] = []
    wood, dark_wood = _hex("#8a6142"), _hex("#5c3b22")
    g = _ground
    if "flowers" in extras and season != "winter":
        for _ in range(70):
            z = rnd.uniform(-10, 6)
            x = _path_x(z) + rnd.choice((-1, 1)) * rnd.uniform(0.6, 3.2)
            col = _hex(rnd.choice(["#f2c94c", "#ffffff", "#eb7fb0", "#b48ef0", "#ff8a5c"]))
            faces += _icosphere((x, g(x, z) + 0.05, z), (0.07, 0.04, 0.07), col, rnd, 0, 0.1)
    if "stones" in extras:
        for k in range(5):
            z = 3.2 + rnd.uniform(-0.1, 0.1)
            x = _path_x(z) - 0.5 + k * 0.25
            faces += _icosphere((x, g(x, z) + 0.02, z + (k % 2) * 0.12), (0.12, 0.05, 0.11), _hex("#a7aea6"), rnd, 0, 0.15)
    if "bridge" in extras:
        z = -3.5
        x0 = _path_x(z)
        y = g(x0, z) + 0.18
        faces += _box(x0, y, z, 1.5, 0.06, 0.55, wood, rnd)
        for sx in (-0.65, 0.65):
            for sz in (-0.25, 0.25):
                faces += _box(x0 + sx, y - 0.2, z + sz, 0.06, 0.55, 0.06, dark_wood, rnd)
        for sz in (-0.25, 0.25):
            faces += _box(x0, y + 0.3, z + sz, 1.4, 0.05, 0.05, dark_wood, rnd)
    if "bench" in extras:
        z = 4.2
        x = _path_x(z) + 2.2
        y = g(x, z)
        faces += _box(x, y + 0.22, z, 0.7, 0.05, 0.22, wood, rnd, 0.3)
        faces += _box(x, y + 0.42, z - 0.1, 0.7, 0.18, 0.04, wood, rnd, 0.3)
        for sx in (-0.28, 0.28):
            faces += _box(x + sx, y, z, 0.05, 0.22, 0.18, dark_wood, rnd, 0.3)
    if "lanterns" in extras:
        for z in (-8, -5, -2, 1, 4):
            x = _path_x(z) + 1.6 * (1 if z % 2 else -1)
            y = g(x, z)
            faces += _box(x, y, z, 0.05, 0.6, 0.05, dark_wood, rnd)
            faces += _icosphere((x, y + 0.66, z), (0.08, 0.09, 0.08), _hex("#ffd36b"), rnd, 0, 0.0)
    if "cabin" in extras:
        x, z = _path_x(-6.5) + 4.2, -6.5
        y = g(x, z) - 0.05
        faces += _box(x, y, z, 1.4, 0.9, 1.1, _hex("#9a6b45"), rnd, 0.4)
        roof = _cone(0.0, 0.7, 1.15, _hex("#7a3b2e"), rnd, 4)
        faces += [(*[(px * 1.0 + x, py + y + 0.9, pz + z) for px, py, pz in f[:3]], f[3]) for f in roof]
        faces += _box(x + 0.35, y + 1.0, z, 0.18, 0.55, 0.18, _hex("#6e6e6e"), rnd)
        faces += _box(x + 0.55, y + 0.3, z + 0.45, 0.28, 0.4, 0.02, _hex("#ffe08a"), rnd, 0.4)  # lit window
    if "deer" in extras:
        x, z = _path_x(-0.5) - 2.6, -0.5
        y = g(x, z)
        fur = _hex("#a0663c")
        faces += _icosphere((x, y + 0.52, z), (0.32, 0.17, 0.14), fur, rnd, 1, 0.05)
        for lx in (-0.2, 0.2):
            for lz in (-0.07, 0.07):
                faces += _frustum(0.0, 0.42, 0.03, 0.025, fur, rnd, 4, x=x + lx, z=z + lz)
        faces += _limb((x + 0.26, y + 0.6, z), (x + 0.4, y + 0.85, z), 0.06, 0.05, fur, rnd, 5)
        faces += _icosphere((x + 0.45, y + 0.88, z), (0.11, 0.07, 0.07), fur, rnd, 0, 0.05)
        for ez in (-0.05, 0.05):  # antlers
            faces += _limb((x + 0.43, y + 0.93, z + ez), (x + 0.38, y + 1.12, z + ez * 3), 0.015, 0.008, dark_wood, rnd, 3)
    if "fox" in extras:
        x, z = _path_x(2.5) + 1.9, 2.5
        y = g(x, z)
        orange = _hex("#e0752d")
        faces += _icosphere((x, y + 0.12, z), (0.22, 0.12, 0.18), orange, rnd, 1, 0.05)
        faces += _icosphere((x + 0.2, y + 0.18, z + 0.05), (0.09, 0.08, 0.08), orange, rnd, 0, 0.05)
        faces += _icosphere((x - 0.2, y + 0.08, z + 0.12), (0.16, 0.06, 0.07), _hex("#f5efe6"), rnd, 0, 0.05)  # tail tip
    if "orchard" in extras:
        for k in range(6):
            x, z = 7.5 + (k % 3) * 1.2, -9.5 + (k // 3) * 1.3
            t = tree_mesh("oak", 5, season, island=False, detail=0)
            faces += transform(t, 0.45, (x, g(x, z) - 0.02, z))
    if "windmill" in extras:
        x, z = -8.5, -10.0
        y = g(x, z)
        faces += _frustum(0.0, 2.4, 0.45, 0.28, _hex("#e9e2d4"), rnd, 8, x=x, z=z)
        roof = _cone(0.0, 0.5, 0.36, _hex("#7a3b2e"), rnd, 8)
        faces += [(*[(px + x, py + y + 2.4, pz + z) for px, py, pz in f[:3]], f[3]) for f in roof]
        hub = (x, y + 2.15, z + 0.35)
        for k in range(4):
            a = k * math.pi / 2 + 0.3
            tip = (hub[0] + math.cos(a) * 1.3, hub[1] + math.sin(a) * 1.3, hub[2])
            faces += _limb(hub, tip, 0.12, 0.1, _hex("#cfc6b4"), rnd, 4)
    # ---- seasons ----
    if "leaf_litter" in extras:  # autumn: fallen leaves settled on the ground
        for _ in range(160):
            z = rnd.uniform(-11, 6)
            x = _path_x(z) + rnd.uniform(-5, 5)
            if abs(x - _path_x(z)) < 0.5:
                continue
            col = _hex(rnd.choice(["#d9822b", "#c0392b", "#e8b43a", "#a0522d"]))
            faces += _icosphere((x, g(x, z) + 0.02, z), (0.09, 0.012, 0.06), col, rnd, 0, 0.2)
    if "blooms" in extras:  # spring: shoots and flowers coming up out of the ground
        for _ in range(90):
            z = rnd.uniform(-10, 6)
            x = _path_x(z) + rnd.choice((-1, 1)) * rnd.uniform(0.6, 4.5)
            y = g(x, z)
            faces += transform(_frustum(0.0, 0.16, 0.015, 0.01, _hex("#4f8a3c"), rnd, 3), 1.0, (x, y, z))
            faces += _icosphere((x, y + 0.18, z), (0.06, 0.04, 0.06),
                                _hex(rnd.choice(["#ffd84d", "#ff8de0", "#ffffff", "#b48ef0", "#ff9f5a"])), rnd, 0, 0.1)
    if "butterflies" in extras:
        for _ in range(9):
            z = rnd.uniform(-6, 4)
            x, y = _path_x(z) + rnd.uniform(-3, 3), g(0, z) + rnd.uniform(0.9, 1.8)
            col = _hex(rnd.choice(["#ffb703", "#8ecae6", "#ff8de0", "#ffffff"]))
            faces += [((x, y, z), (x - 0.16, y + 0.1, z - 0.05), (x - 0.12, y - 0.06, z + 0.04), col),
                      ((x, y, z), (x + 0.16, y + 0.1, z - 0.05), (x + 0.12, y - 0.06, z + 0.04), col)]
    if "rabbits" in extras or "bunny" in extras:
        for k in range(3 if "rabbits" in extras else 1):
            z = -2.0 + k * 3.1
            x = _path_x(z) + (2.1 if k % 2 else -2.3)
            y = g(x, z)
            fur = _hex("#f4f1ea" if "bunny" in extras else "#b08968")
            faces += _icosphere((x, y + 0.12, z), (0.16, 0.12, 0.12), fur, rnd, 1, 0.05)
            faces += _icosphere((x + 0.14, y + 0.24, z), (0.08, 0.07, 0.07), fur, rnd, 0, 0.05)
            for ez in (-0.03, 0.03):
                faces += _limb((x + 0.15, y + 0.29, z + ez), (x + 0.13, y + 0.45, z + ez * 2), 0.025, 0.015, fur, rnd, 3)
    if "snowfall" in extras:  # winter: flakes hanging in the air (the cards add falling snow on top)
        for _ in range(120):
            x, y, z = rnd.uniform(-9, 9), rnd.uniform(0.6, 6.0), rnd.uniform(-11, 6)
            faces += _icosphere((x, g(x, z) + y, z), (0.045, 0.045, 0.045), _hex("#ffffff"), rnd, 0, 0.0)
    # ---- holidays ----
    if "lights" in extras:  # Christmas: strings of coloured lights along both banks
        cols = ["#ff4d4d", "#ffd84d", "#4dd2ff", "#ff8de0", "#7dff7a"]
        for side in (-1, 1):
            for k in range(46):
                z = -10.5 + k * 0.38
                x = _path_x(z) + side * 0.62
                faces += _icosphere((x, g(x, z) + 0.18 + 0.05 * math.sin(k * 1.3), z), (0.045, 0.045, 0.045),
                                    _hex(cols[k % len(cols)]), rnd, 0, 0.0)
    if "presents" in extras:
        for k in range(5):
            z = 3.0 + k * 0.5
            x = _path_x(z) + (1.2 if k % 2 else -1.25)
            faces += _box(x, g(x, z), z, 0.28, 0.22, 0.28, _hex(["#d62828", "#2a9d8f", "#f4a261", "#3a86ff", "#8338ec"][k]),
                          rnd, k * 0.4)
            faces += _box(x, g(x, z) + 0.22, z, 0.3, 0.03, 0.07, _hex("#ffd84d"), rnd, k * 0.4)
    if "eggs" in extras:  # Easter: painted eggs hidden in the grass
        for _ in range(22):
            z = rnd.uniform(-8, 5)
            x = _path_x(z) + rnd.choice((-1, 1)) * rnd.uniform(0.8, 3.5)
            faces += _icosphere((x, g(x, z) + 0.08, z), (0.07, 0.1, 0.07),
                                _hex(rnd.choice(["#ff9ec7", "#9ad0ff", "#ffe066", "#b6f09c", "#c9a7ff"])), rnd, 1, 0.0)
    if "pumpkins" in extras:  # Halloween: pumpkins with a warm glow
        for _ in range(12):
            z = rnd.uniform(-8, 5)
            x = _path_x(z) + rnd.choice((-1, 1)) * rnd.uniform(0.9, 3.2)
            y = g(x, z)
            faces += _icosphere((x, y + 0.13, z), (0.22, 0.15, 0.22), _hex("#f77f00"), rnd, 1, 0.08)
            faces += transform(_frustum(0.0, 0.1, 0.03, 0.02, _hex("#4f772d"), rnd, 4), 1.0, (x, y + 0.26, z))
            faces += _icosphere((x + 0.15, y + 0.15, z), (0.03, 0.04, 0.05), _hex("#ffe08a"), rnd, 0, 0.0)  # carved face
    if "red_lanterns" in extras or "lanterns_gold" in extras:
        col = _hex("#e63946" if "red_lanterns" in extras else "#ffd166")
        for z in (-9, -6.5, -4, -1.5, 1, 3.5):
            for side in (-1, 1):
                x = _path_x(z) + side * 1.4
                y = g(x, z)
                faces += _box(x, y, z, 0.04, 1.1, 0.04, _hex("#5c3b22"), rnd)
                faces += _icosphere((x, y + 1.05, z), (0.13, 0.17, 0.13), col, rnd, 1, 0.0)
    if "hearts" in extras:  # Valentine's: hearts floating over the valley
        for _ in range(14):
            x, y, z = rnd.uniform(-6, 6), rnd.uniform(1.5, 4.5), rnd.uniform(-9, 3)
            col = _hex(rnd.choice(["#ff4d6d", "#ff8fa3", "#c9184a"]))
            faces += _icosphere((x - 0.09, g(0, z) + y, z), (0.11, 0.11, 0.06), col, rnd, 0, 0.0)
            faces += _icosphere((x + 0.09, g(0, z) + y, z), (0.11, 0.11, 0.06), col, rnd, 0, 0.0)
            faces += [((x - 0.2, g(0, z) + y - 0.02, z), (x + 0.2, g(0, z) + y - 0.02, z), (x, g(0, z) + y - 0.28, z), col)]
    if "clover" in extras:
        for _ in range(60):
            z = rnd.uniform(-10, 6)
            x = _path_x(z) + rnd.choice((-1, 1)) * rnd.uniform(0.6, 4)
            for k in range(3):
                a = k * 2.09
                faces += _icosphere((x + math.cos(a) * 0.07, g(x, z) + 0.04, z + math.sin(a) * 0.07), (0.07, 0.015, 0.07),
                                    _hex("#2e9e4f"), rnd, 0, 0.05)
    if "birds" in extras:
        for _ in range(7):
            x, y, z = rnd.uniform(-5, 5), rnd.uniform(4.0, 6.0), rnd.uniform(-9, 0)
            dark = _hex("#2f3437")
            faces += [((x, y, z), (x - 0.28, y + 0.12, z - 0.05), (x - 0.05, y, z + 0.05), dark),
                      ((x, y, z), (x + 0.28, y + 0.12, z - 0.05), (x + 0.05, y, z + 0.05), dark)]
    return faces


def valley_mesh(trees: tuple[tuple[int, str, int], ...], season: str = "summer", slots: int = 56,
                view_angle: float = 0.0, extras: tuple[str, ...] = ()) -> list[Face]:
    """A wide valley: rolling hills, a winding stream and a ring of mountains. trees = ((slot, species, stage), ...)
    with slot 0 the oldest day (far up the valley) and slots-1 today (closest to you)."""
    rnd = random.Random(f"valley-{season}")
    grass = _hex(GRASS.get(season, GRASS["summer"]))
    hill = _vary(grass, random.Random(1), 0) if season == "winter" else tuple(int(c * 0.82) for c in grass)
    water = _hex(WATER.get(season, "#5aa9d6"))
    faces: list[Face] = []
    step, R = 0.75, 16.5
    n = int(2 * R / step)
    xs = [-R + i * step for i in range(n + 1)]
    H = [[_ground(x, z) for z in xs] for x in xs]
    for i in range(n):
        for j in range(n):
            x0, x1, z0, z1 = xs[i], xs[i + 1], xs[j], xs[j + 1]
            cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
            if math.hypot(cx, cz) > R + 0.3:
                continue
            p = [(x0, H[i][j], z0), (x1, H[i + 1][j], z0), (x1, H[i + 1][j + 1], z1), (x0, H[i][j + 1], z1)]
            dx = abs(cx - _path_x(cz))
            h = (H[i][j] + H[i + 1][j + 1]) / 2
            if dx < 0.42 and math.hypot(cx, cz) < 15.5:
                col = water
            else:
                t = max(0.0, min(1.0, h / 1.6))
                col = tuple(int(grass[k] * (1 - t) + hill[k] * t) for k in range(3))
            below = (cx, h - 5, cz)
            faces += [(*_outward((p[0], p[1], p[2]), below), _vary(col, rnd, 0.04)),
                      (*_outward((p[0], p[2], p[3]), below), _vary(col, rnd, 0.04))]
    # Mountains all round; only the ones beyond the valley from this viewpoint are drawn (the near ones would block it)
    rock, snowcap = _hex("#7d8a86"), _hex("#f4f7fa")
    va = math.radians(view_angle)
    for k in range(14):
        ang = k * 2 * math.pi / 14 + rnd.uniform(-0.15, 0.15)
        d = rnd.uniform(17.0, 19.5)
        mx, mz, mh, mr = math.cos(ang) * d, math.sin(ang) * d, rnd.uniform(3.5, 6.0), rnd.uniform(3.0, 4.4)
        if -mx * math.sin(va) + mz * math.cos(va) > -6.0:  # view-space depth: keep only the far side
            continue
        base = _ground(mx, mz) - 0.5
        faces += transform(_cone(0.0, mh * 0.62, mr, rock, rnd, 7), 1.0, (mx, base, mz))
        faces += transform(_cone(0.0, mh * 0.38, mr * 0.38, snowcap, rnd, 7), 1.0, (mx, base + mh * 0.62 - 0.05, mz))
    # A few boulders on the slopes, sparse on purpose
    for _ in range(10):
        x, z = rnd.uniform(-7, 7), rnd.uniform(-7, 7)
        if abs(x - _path_x(z)) > 2.6:
            faces += _icosphere((x, _ground(x, z) + 0.05, z), (0.22, 0.14, 0.2), _hex("#9aa59a"), rnd, 0, 0.2)
    # Trees along both banks, oldest far away, today in front
    for slot, species, stage in trees:
        if "xmas_trees" in extras:  # Christmas: a valley of decorated firs
            species = "pine"
        z = -11.0 + 17.0 * slot / max(1, slots - 1)
        side = 1 if slot % 2 else -1
        x = _path_x(z) + side * (0.95 + random.Random(slot).uniform(0.0, 0.9))
        tree = tree_mesh(species, stage, season, island=False, detail=0)
        tree = _tree_decor(tree, species, stage, tuple(e for e in extras if e in ("lights", "star", "red_lanterns")),
                           random.Random(slot))
        faces += transform(tree, 0.62, (x, _ground(x, z) - 0.02, z))
    faces += _decor(extras, season, random.Random(f"decor-{season}"))
    return faces


@lru_cache(maxsize=64)
def forest_png(trees: tuple[tuple[int, str, int], ...], angle: int = 0, width: int = 640, height: int = 400,
               season: str = "summer", extras: tuple[str, ...] = ()) -> bytes:
    top, horizon = SKIES.get(season, SKIES["summer"])
    celestial = "sun" if "sun" in extras else None
    if "moon" in extras:  # Halloween night
        top, horizon, celestial = (34, 24, 64), (240, 140, 70), "moon"
    elif "lanterns_gold" in extras:  # New Year's Eve: a deep evening sky for the fireworks
        top, horizon = (20, 30, 70), (120, 90, 160)
    elif "aurora" in extras:  # a green-violet night-ish sky for the long-streak reward
        top, horizon = (29, 43, 79), (79, 195, 161)
    return render(valley_mesh(trees, season, view_angle=angle, extras=extras), angle_deg=angle, size=width, height=height,
                  elevation_deg=VALLEY_CAM["elevation"], supersample=2, shadow=False, snow=season == "winter",
                  zoom=VALLEY_CAM["zoom"], center_y=VALLEY_CAM["center_y"], camera_dist=VALLEY_CAM["dist"],
                  fog=(VALLEY_CAM["dist"] + 2, VALLEY_CAM["dist"] + 22, horizon), sky=(top, horizon), celestial=celestial)


VALLEY_CAM = {"dist": 23.0, "elevation": 19.0, "zoom": 0.105, "center_y": 0.62}


def available() -> bool:
    try:
        import PIL  # noqa: F401
        return True
    except Exception:
        return False
