"""Turn a FurnitureSpec into a list of flat CNC panels positioned in 3D.

World axes: X = width, Y = depth (0 = front, +Y = back), Z = height. Units: mm.
Every part is a rectangular sheet panel (plywood/MDF), which is what a 3-axis
CNC router cuts. Each panel knows its thickness axis, so its 2D cut outline is
the box size along the other two axes. Joinery holes are derived from where
panels touch each other.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import List, Optional, Tuple

import math

from .spec import FurnitureSpec, FurnitureType, CASE_TYPES, preset_for

# brightness factor per role, applied to the design's finish colour
ROLE_SHADE = {
    "carcass": 1.0, "top": 0.92, "shelf": 1.06, "back": 0.8, "door": 1.1, "drawer_front": 1.1,
    "drawer_box": 1.12, "base": 0.7, "leg": 0.7, "rail": 0.88, "slat": 1.06, "rib": 1.0,
}


def _tint(hexcol: str, f: float) -> str:
    h = (hexcol or "#c8a27a").lstrip("#")
    try:
        rgb = [int(h[i:i + 2], 16) for i in (0, 2, 4)]
    except ValueError:
        rgb = [200, 162, 122]
    if f >= 1:
        rgb = [int(c + (255 - c) * (f - 1) * 1.6) for c in rgb]
    else:
        rgb = [int(c * f) for c in rgb]
    return "#" + "".join(f"{max(0, min(255, c)):02x}" for c in rgb)


@dataclass
class Hole:
    x: float  # panel-local 2D coordinates (mm), origin bottom-left of the cut outline
    y: float
    diameter: float
    depth: float  # 0 = through
    kind: str  # "confirmat", "shelf_pin", "hinge_cup", "rod"


@dataclass
class Panel:
    name: str
    role: str
    x: float
    y: float
    z: float
    sx: float
    sy: float
    sz: float
    axis: int  # thickness axis: 0=X, 1=Y, 2=Z
    section: str = "main"
    holes: List[Hole] = field(default_factory=list)
    finish: str = "#c8a27a"
    # Optional free-form cut outline in panel-local 2D coords (same frame as holes). None = rectangle.
    outline: Optional[List[List[float]]] = None

    @property
    def thickness(self) -> float:
        return (self.sx, self.sy, self.sz)[self.axis]

    def cut_axes(self) -> Tuple[int, int]:
        return tuple(a for a in (0, 1, 2) if a != self.axis)  # type: ignore[return-value]

    @property
    def cut_size(self) -> Tuple[float, float]:
        s = (self.sx, self.sy, self.sz)
        a, b = self.cut_axes()
        return s[a], s[b]

    @property
    def color(self) -> str:
        return _tint(self.finish, ROLE_SHADE.get(self.role, 1.0))

    def outline2d(self) -> List[Tuple[float, float]]:
        if self.outline:
            return [(u, v) for u, v in self.outline]
        w, h = self.cut_size
        return [(0, 0), (w, 0), (w, h), (0, h)]

    def mesh(self):
        """World-space triangle mesh: (vertices [(x,y,z)], triangles [(i,j,k)]), outward-facing."""
        pts = self.outline2d()
        if _signed_area(pts) < 0:
            pts = pts[::-1]
        tris2d = _triangulate(pts)
        a, b = self.cut_axes()
        origin = (self.x, self.y, self.z)
        t = self.thickness
        n = len(pts)
        verts = []
        for w in (0.0, t):
            for u, v in pts:
                c = [0.0, 0.0, 0.0]
                c[a], c[b], c[self.axis] = origin[a] + u, origin[b] + v, origin[self.axis] + w
                verts.append(tuple(round(q, 3) for q in c))
        # (a, b, axis) handedness decides which cap faces +axis
        right = (a, b, self.axis) in ((0, 1, 2), (1, 2, 0), (2, 0, 1))
        tris = []
        for i, j, k in tris2d:
            if right:
                tris.append((n + i, n + j, n + k)); tris.append((k, j, i))
            else:
                tris.append((i, j, k)); tris.append((n + k, n + j, n + i))
        for i in range(n):
            j = (i + 1) % n
            if right:
                tris.append((i, j, n + j)); tris.append((i, n + j, n + i))
            else:
                tris.append((j, i, n + i)); tris.append((j, n + i, n + j))
        return verts, tris

    def to_dict(self) -> dict:
        d = asdict(self)
        d["thickness"] = round(self.thickness, 2)
        d["cut_length"], d["cut_width"] = (round(v, 2) for v in self.cut_size)
        d["color"] = self.color
        return d


def _signed_area(pts) -> float:
    return 0.5 * sum(pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
                     for i in range(len(pts)))


_TRI_CACHE: dict = {}


def _triangulate(pts) -> List[Tuple[int, int, int]]:
    """Ear clipping for a simple CCW polygon."""
    key = tuple((round(u, 2), round(v, 2)) for u, v in pts)
    if key in _TRI_CACHE:
        return _TRI_CACHE[key]
    if len(pts) == 4 and _signed_area(pts) > 0:
        res = [(0, 1, 2), (0, 2, 3)]
        _TRI_CACHE[key] = res
        return res
    idx = list(range(len(pts)))
    res = []

    def cross(o, a, b):
        return (a[0] - o[0]) * (b[1] - o[1]) - (a[1] - o[1]) * (b[0] - o[0])

    def inside(p, a, b, c):
        return cross(a, b, p) >= 0 and cross(b, c, p) >= 0 and cross(c, a, p) >= 0

    guard = 0
    while len(idx) > 3 and guard < len(pts) * len(pts):
        guard += 1
        found = False
        for k in range(len(idx)):
            i0, i1, i2 = idx[k - 1], idx[k], idx[(k + 1) % len(idx)]
            a, b, c = pts[i0], pts[i1], pts[i2]
            if cross(a, b, c) <= 1e-9:
                continue
            if any(inside(pts[j], a, b, c) for j in idx if j not in (i0, i1, i2)):
                continue
            res.append((i0, i1, i2))
            idx.pop(k)
            found = True
            break
        if not found:  # degenerate / self-touching outline: fan the rest so we still get a solid
            break
    for k in range(1, len(idx) - 1):
        res.append((idx[0], idx[k], idx[k + 1]))
    _TRI_CACHE[key] = res
    return res


class Builder:
    def __init__(self) -> None:
        self.panels: List[Panel] = []
        self._counts: dict = {}

    def add(self, name, role, x, y, z, sx, sy, sz, section="main"):
        if min(sx, sy, sz) <= 0.5:
            return None
        axis = min(range(3), key=lambda i: (sx, sy, sz)[i])
        key = name
        self._counts[key] = self._counts.get(key, 0) + 1
        n = self._counts[key]
        label = name if n == 1 else f"{name} {n}"
        p = Panel(label, role, x, y, z, sx, sy, sz, axis, section)
        self.panels.append(p)
        return p


# ---------------------------------------------------------------- case pieces
def _case(spec: FurnitureSpec, b: Builder) -> None:
    W, D, H, t, bt = spec.width, spec.depth, spec.height, spec.thickness, spec.back_thickness
    gap = 2.0
    base_h = spec.base_height if spec.base in ("plinth", "legs") else 0.0
    oh = spec.top_overhang
    top_t = t
    # carcass sits inside the overhang
    cw = W - 2 * oh
    cx0 = oh
    z0 = base_h
    side_bottom = 0.0 if spec.base == "slab" else z0
    carcass_top = H - top_t

    # sides
    b.add("Side Left", "carcass", cx0, 0, side_bottom, t, D - (oh > 0) * 0, carcass_top - side_bottom, "carcass")
    b.add("Side Right", "carcass", cx0 + cw - t, 0, side_bottom, t, D, carcass_top - side_bottom, "carcass")
    # top (full width incl. overhang)
    b.add("Top", "top", 0, 0, carcass_top, W, D, top_t, "carcass")
    # bottom between sides
    inner_x0, inner_x1 = cx0 + t, cx0 + cw - t
    b.add("Bottom", "carcass", inner_x0, 0, z0, inner_x1 - inner_x0, D - bt, t, "carcass")
    # back panel (sits behind bottom, between sides)
    back_w, back_h = inner_x1 - inner_x0, carcass_top - z0
    max_short = 1190.0  # usable short side of a 2440 x 1220 sheet
    pieces = 1 if min(back_w, back_h) <= max_short else int(back_h // max_short) + 1
    for k in range(pieces):
        ph = back_h / pieces
        b.add("Back", "back", inner_x0, D - bt, z0 + k * ph, back_w, bt, ph, "carcass")

    # base
    if spec.base == "plinth" and base_h > 0:
        b.add("Plinth Front", "base", inner_x0, 60, 0, inner_x1 - inner_x0, t, base_h, "base")
        b.add("Plinth Back", "base", inner_x0, D - bt - t - 10, 0, inner_x1 - inner_x0, t, base_h, "base")
    elif spec.base == "legs" and base_h > 0:
        leg = max(50.0, t * 3)
        for (lx, ly, nm) in ((cx0 + 30, 30, "Leg FL"), (cx0 + cw - 30 - leg, 30, "Leg FR"),
                             (cx0 + 30, D - 30 - leg, "Leg BL"), (cx0 + cw - 30 - leg, D - 30 - leg, "Leg BR")):
            # legs as two crossed panels -> represent as a single panel-leg (CNC-cut plywood L leg front face)
            b.add(nm + " A", "leg", lx, ly, 0, leg, t, base_h, "base")
            b.add(nm + " B", "leg", lx, ly + t, 0, t, leg - t, base_h, "base")

    # bays
    inner_w = inner_x1 - inner_x0
    cols = spec.columns or []
    n = len(cols)
    divider_total = (n - 1) * t
    ratio_sum = sum(c.width_ratio for c in cols) or 1
    usable = inner_w - divider_total
    interior_z0, interior_z1 = z0 + t, carcass_top
    interior_h = interior_z1 - interior_z0
    shelf_depth = D - bt - 20  # set back 20mm from front for doors
    x = inner_x0
    for i, col in enumerate(cols):
        cw_i = usable * col.width_ratio / ratio_sum
        sec = f"bay{i + 1}"
        if col.front == "drawers" and col.drawers > 0:
            dn = col.drawers
            front_h = (interior_h + t - gap * (dn + 1)) / dn
            for k in range(dn):
                fz = z0 + gap + k * (front_h + gap)
                b.add(f"Drawer Front B{i+1}", "drawer_front", x - t / 2 + gap if n > 1 else x - t + gap,
                      -t, fz, cw_i + (t if n > 1 else 2 * t) - 2 * gap, t, front_h, sec)
                # drawer box (12mm sides on 18mm material, inset 13mm each side for runners)
                bt2 = max(12.0, t - 6)
                box_w = cw_i - 26
                box_h = max(60.0, front_h - 40)
                box_d = min(D - bt - 20, 550)
                bx0 = x + 13
                bz = fz + 15
                b.add(f"Drawer Side L B{i+1}", "drawer_box", bx0, 0, bz, bt2, box_d, box_h, sec)
                b.add(f"Drawer Side R B{i+1}", "drawer_box", bx0 + box_w - bt2, 0, bz, bt2, box_d, box_h, sec)
                b.add(f"Drawer Back B{i+1}", "drawer_box", bx0 + bt2, box_d - bt2, bz, box_w - 2 * bt2, bt2, box_h, sec)
                b.add(f"Drawer Inner Front B{i+1}", "drawer_box", bx0 + bt2, 0, bz, box_w - 2 * bt2, bt2, box_h, sec)
                b.add(f"Drawer Bottom B{i+1}", "drawer_box", bx0 + bt2, bt2, bz - bt, box_w - 2 * bt2,
                      box_d - 2 * bt2, bt, sec)
        else:
            for k in range(col.shelves):
                sz = interior_z0 + (k + 1) * (interior_h / (col.shelves + 1)) - t / 2
                b.add(f"Shelf B{i+1}", "shelf", x, 0 if col.front == "open" else 20, sz, cw_i, shelf_depth if col.front != "open" else D - bt, t, sec)
            if col.front == "doors":
                door_w_total = cw_i + (t if n > 1 else 2 * t)
                dx0 = x - (t / 2 if (n > 1 and i > 0) else t)
                if i == n - 1 and n > 1:
                    door_w_total = cw_i + t * 1.5
                elif i == 0 and n > 1:
                    door_w_total = cw_i + t * 1.5
                leaves = 2 if door_w_total > 600 else 1
                lw = (door_w_total - gap * (leaves + 1)) / leaves
                dz = z0 + gap
                dh = carcass_top - z0 - 2 * gap
                for k in range(leaves):
                    b.add(f"Door B{i+1}", "door", dx0 + gap + k * (lw + gap), -t, dz, lw, t, dh, sec)
        x += cw_i
        if i < n - 1:
            b.add("Divider", "carcass", x, 0, z0 + t, t, D - bt, carcass_top - z0 - t, "carcass")
            x += t


# ---------------------------------------------------------------- tables etc.
def _table(spec: FurnitureSpec, b: Builder) -> None:
    W, D, H, t = spec.width, spec.depth, spec.height, spec.thickness
    top_t = max(t, 25.0) if spec.furniture_type == FurnitureType.table else t
    oh = spec.top_overhang
    b.add("Table Top", "top", 0, 0, H - top_t, W, D, top_t, "top")
    leg_h = H - top_t
    if spec.base == "slab":
        for nm, lx in (("Slab Leg Left", oh), ("Slab Leg Right", W - oh - t)):
            b.add(nm, "leg", lx, oh, 0, t, D - 2 * oh, leg_h, "base")
        b.add("Modesty Panel", "rail", oh + t, D - oh - t - 40, leg_h * 0.45, W - 2 * oh - 2 * t, t, leg_h * 0.55, "base")
        if spec.furniture_type in (FurnitureType.coffee_table,) and spec.columns and spec.columns[0].shelves:
            b.add("Lower Shelf", "shelf", oh + t, oh, 80, W - 2 * oh - 2 * t, D - 2 * oh, t, "base")
    else:
        leg = 70.0
        apron_h = min(100.0, leg_h * 0.2)
        corners = ((oh, oh), (W - oh - leg, oh), (oh, D - oh - leg), (W - oh - leg, D - oh - leg))
        for k, (lx, ly) in enumerate(corners):
            b.add(f"Leg {k+1} A", "leg", lx, ly, 0, leg, t, leg_h, "base")
            b.add(f"Leg {k+1} B", "leg", lx if k % 2 == 0 else lx + leg - t, ly + t, 0, t, leg - t, leg_h, "base")
        b.add("Apron Front", "rail", oh + leg, oh, leg_h - apron_h, W - 2 * oh - 2 * leg, t, apron_h, "base")
        b.add("Apron Back", "rail", oh + leg, D - oh - t, leg_h - apron_h, W - 2 * oh - 2 * leg, t, apron_h, "base")
        b.add("Apron Left", "rail", oh, oh + leg, leg_h - apron_h, t, D - 2 * oh - 2 * leg, apron_h, "base")
        b.add("Apron Right", "rail", W - oh - t, oh + leg, leg_h - apron_h, t, D - 2 * oh - 2 * leg, apron_h, "base")
    if spec.furniture_type == FurnitureType.desk:
        # small drawer pedestal under the right side
        pw, ph = 400.0, 140.0
        px = W - oh - t - pw
        b.add("Pedestal Shelf", "shelf", px, oh + 20, H - top_t - ph, pw, D - 2 * oh - 80, t, "pedestal")
        b.add("Pedestal Side", "carcass", px - t, oh + 20, H - top_t - ph, t, D - 2 * oh - 80, ph, "pedestal")


def _bench(spec: FurnitureSpec, b: Builder) -> None:
    W, D, H, t = spec.width, spec.depth, spec.height, spec.thickness
    seat_t = t * 2  # laminated double seat
    oh = spec.top_overhang
    b.add("Seat Upper", "top", 0, 0, H - t, W, D, t, "seat")
    b.add("Seat Lower", "top", 0, 0, H - seat_t, W, D, t, "seat")
    for nm, lx in (("Leg Left", oh + 40), ("Leg Right", W - oh - 40 - t)):
        b.add(nm, "leg", lx, 20, 0, t, D - 40, H - seat_t, "base")
    b.add("Stretcher", "rail", oh + 40 + t, D / 2 - t / 2, 120, W - 2 * oh - 80 - 2 * t, t, 120, "base")


def _bed(spec: FurnitureSpec, b: Builder) -> None:
    W, L, H, t = spec.width, spec.depth, spec.height, spec.thickness
    rail_h = 220.0
    rail_z = max(spec.base_height - rail_h / 2, 100.0)
    b.add("Headboard", "carcass", 0, L - t, 0, W, t, H, "head")
    b.add("Footboard", "carcass", 0, 0, 0, W, t, rail_z + rail_h + 80, "foot")
    b.add("Side Rail Left", "rail", 0, t, rail_z, t, L - 2 * t, rail_h, "frame")
    b.add("Side Rail Right", "rail", W - t, t, rail_z, t, L - 2 * t, rail_h, "frame")
    b.add("Centre Rail", "rail", W / 2 - t / 2, t, rail_z, t, L - 2 * t, rail_h - 40, "frame")
    n = int((L - 2 * t) // 160)
    for k in range(n):
        y = t + 40 + k * ((L - 2 * t - 80 - 90) / max(n - 1, 1))
        b.add("Slat", "slat", t, y, rail_z + rail_h - 40 + 22, W - 2 * t, 90, t, "slats")


def _chair(spec: FurnitureSpec, b: Builder) -> None:
    W, D, H, t = spec.width, spec.depth, spec.height, spec.thickness
    seat_h = spec.base_height or 450
    b.add("Side Frame Left", "leg", 0, 0, 0, t, D, seat_h, "frame")
    b.add("Side Frame Right", "leg", W - t, 0, 0, t, D, seat_h, "frame")
    b.add("Back Post Left", "leg", 0, D - 60, seat_h, t, 60, H - seat_h, "frame")
    b.add("Back Post Right", "leg", W - t, D - 60, seat_h, t, 60, H - seat_h, "frame")
    b.add("Seat", "top", t, 0, seat_h - t, W - 2 * t, D, t, "seat")
    b.add("Backrest", "top", t, D - 40, seat_h + (H - seat_h) * 0.45, W - 2 * t, t, (H - seat_h) * 0.5, "back")
    b.add("Front Stretcher", "rail", t, 40, 140, W - 2 * t, t, 80, "frame")


# ---------------------------------------------------------------- ribbed (curved profile) pieces
def _catmull(points, samples=10):
    if len(points) < 3:
        return points
    pts = [points[0]] + points + [points[-1]]
    out = []
    for i in range(1, len(pts) - 2):
        p0, p1, p2, p3 = pts[i - 1], pts[i], pts[i + 1], pts[i + 2]
        for s_ in range(samples):
            t = s_ / samples
            t2, t3 = t * t, t * t * t
            out.append(tuple(0.5 * ((2 * p1[k]) + (-p0[k] + p2[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
                                    + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3) for k in (0, 1)))
    out.append(points[-1])
    # drop near-duplicates
    clean = [out[0]]
    for q in out[1:]:
        if math.dist(q, clean[-1]) > 2.0:
            clean.append(q)
    return clean


def _band_outline(center, half):
    """Offset an open centre line both ways and close it with round end caps."""
    n = len(center)
    normals = []
    for i in range(n):
        a = center[max(i - 1, 0)]
        b = center[min(i + 1, n - 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        L = math.hypot(dx, dy) or 1.0
        normals.append((-dy / L, dx / L))
    left = [(c[0] + nx * half, c[1] + ny * half) for c, (nx, ny) in zip(center, normals)]
    right = [(c[0] - nx * half, c[1] - ny * half) for c, (nx, ny) in zip(center, normals)]

    def cap(c, nrm, forward):
        ang0 = math.atan2(nrm[1], nrm[0])
        steps = 8
        pts = []
        for k in range(1, steps):
            ang = ang0 - math.pi * k / steps if forward else ang0 + math.pi * k / steps
            pts.append((c[0] + math.cos(ang) * half, c[1] + math.sin(ang) * half))
        return pts

    end_cap = cap(center[-1], normals[-1], True)
    start_cap = cap(center[0], (-normals[0][0], -normals[0][1]), True)
    return left + end_cap + right[::-1] + start_cap


def _ribbed(spec: FurnitureSpec, b: Builder) -> None:
    W, D, H, t = spec.width, spec.depth, spec.height, spec.thickness
    band = min(spec.band_width, D / 3, H / 3)
    prof = spec.profile if len(spec.profile) >= 3 else preset_for(spec.furniture_type)
    # scale the normalised centre line so the band fits exactly inside depth x height
    ctrl = [(band / 2 + p.y * (D - band), band / 2 + p.z * (H - band)) for p in prof]
    center = _catmull(ctrl, 10)
    outline = _band_outline(center, band / 2)
    if _signed_area(outline) < 0:
        outline = outline[::-1]
    minu = min(u for u, _ in outline)
    minv = min(v for _, v in outline)
    outline = [(round(u - minu, 2), round(v - minv, 2)) for u, v in outline]
    center = [(u - minu, v - minv) for u, v in center]
    ou = max(u for u, _ in outline)
    ov = max(v for _, v in outline)
    # connecting rods along the centre line
    holes = []
    total = sum(math.dist(center[i], center[i + 1]) for i in range(len(center) - 1))
    spacing = max(160.0, total / 9)
    dist_acc, next_at = 0.0, max(60.0, (total % spacing) / 2 + 60)
    for i in range(len(center) - 1):
        seg = math.dist(center[i], center[i + 1])
        while next_at <= dist_acc + seg and next_at < total - 60:
            f = (next_at - dist_acc) / seg if seg else 0
            u = center[i][0] + (center[i + 1][0] - center[i][0]) * f
            v = center[i][1] + (center[i + 1][1] - center[i][1]) * f
            holes.append(Hole(round(u, 2), round(v, 2), 10.0, 0.0, "rod"))
            next_at += spacing
        dist_acc += seg
    gap = spec.rib_gap
    n = max(2, int((W + gap) // (t + gap)))
    pitch = (W - t) / (n - 1)
    oy = (D - ou) / 2
    for k in range(n):
        p = b.add("Rib", "rib", round(k * pitch, 2), oy, 0.0, t, ou, ov, "ribs")
        if p:
            p.axis = 0
            p.outline = [list(q) for q in outline]
            p.holes = [Hole(h.x, h.y, h.diameter, h.depth, h.kind) for h in holes]


# ---------------------------------------------------------------- joinery
def _overlap(a0, a1, b0, b1):
    return max(a0, b0), min(a1, b1)


def _add_joinery(panels: List[Panel]) -> None:
    """Add confirmat holes wherever a panel's end butts into another panel's face."""
    eps = 0.6
    for A in panels:
        if A.role in ("back", "door", "drawer_front"):
            continue
        amin = (A.x, A.y, A.z)
        amax = (A.x + A.sx, A.y + A.sy, A.z + A.sz)
        ax = A.axis
        for B in panels:
            if B is A or B.axis == ax or B.role in ("back", "door", "drawer_front"):
                continue
            bmin = (B.x, B.y, B.z)
            bmax = (B.x + B.sx, B.y + B.sy, B.z + B.sz)
            touching = abs(bmin[ax] - amax[ax]) < eps or abs(bmax[ax] - amin[ax]) < eps
            if not touching:
                continue
            others = [i for i in range(3) if i != ax]
            ov = [_overlap(amin[i], amax[i], bmin[i], bmax[i]) for i in others]
            if any(o[1] - o[0] < 1 for o in ov):
                continue
            # contact strip on A: B's thickness axis is short, the other runs along the joint
            bt_axis = B.axis
            run_axis = [i for i in others if i != bt_axis][0]
            centre = (bmin[bt_axis] + bmax[bt_axis]) / 2
            r0, r1 = ov[others.index(run_axis)]
            length = r1 - r0
            if length < 40:
                continue
            count = max(2, int(length // 250) + 1)
            inset = min(50.0, length / 4)
            positions = [r0 + inset + k * (length - 2 * inset) / (count - 1) for k in range(count)]
            ca, cb = A.cut_axes()
            for p in positions:
                world = {bt_axis: centre, run_axis: p}
                lx = world[ca] - amin[ca]
                ly = world[cb] - amin[cb]
                A.holes.append(Hole(round(lx, 2), round(ly, 2), 7.0, 0.0, "confirmat"))
    # shelf pin rows on carcass sides/dividers (32 mm system)
    for P in panels:
        if P.role == "carcass" and P.axis == 0 and P.cut_size[1] > 400:
            dlen, hlen = P.cut_size
            for yrow in (37.0, dlen - 37.0 - 20):
                z = 160.0
                while z < hlen - 160:
                    P.holes.append(Hole(round(yrow, 2), round(z, 2), 5.0, 12.0, "shelf_pin"))
                    z += 32 * 4
    # hinge cups on doors
    for P in panels:
        if P.role == "door":
            w, h = P.cut_size
            for hz in (100.0, h - 100.0):
                P.holes.append(Hole(22.5, round(hz, 2), 35.0, 13.0, "hinge_cup"))


def build_panels(spec: FurnitureSpec) -> List[Panel]:
    b = Builder()
    ft = spec.furniture_type
    if spec.construction == "ribbed" or ft == FurnitureType.lounge_chair:
        _ribbed(spec, b)
    elif ft in CASE_TYPES:
        _case(spec, b)
    elif ft in (FurnitureType.table, FurnitureType.coffee_table, FurnitureType.desk):
        _table(spec, b)
    elif ft == FurnitureType.bench:
        _bench(spec, b)
    elif ft == FurnitureType.bed:
        _bed(spec, b)
    elif ft == FurnitureType.chair:
        _chair(spec, b)
    for p in b.panels:
        p.finish = spec.color
        p.x, p.y, p.z, p.sx, p.sy, p.sz = (round(v, 2) for v in (p.x, p.y, p.z, p.sx, p.sy, p.sz))
    if not (spec.construction == "ribbed" or ft == FurnitureType.lounge_chair):
        _add_joinery(b.panels)
    return b.panels
