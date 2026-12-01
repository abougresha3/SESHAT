"""CNC outputs: one DXF per part, nested sheet layouts, orthographic drawings, cut list."""
from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path
from typing import List, Tuple

import ezdxf
from ezdxf.enums import TextEntityAlignment

from ..geometry import Panel
from ..spec import FurnitureSpec

LAYERS = {
    "CUT_OUTSIDE": 1,     # red   - profile cut, outside of line
    "DRILL_CONFIRMAT": 5, # blue  - 7mm through
    "DRILL_SHELF_PIN": 3, # green - 5mm x 12 deep
    "POCKET_HINGE": 6,    # magenta - 35mm x 13 deep
    "DRILL_ROD": 4,       # cyan  - 10mm through, connecting rods
    "LABEL": 7,
    "SHEET": 8,
    "DIM": 2,
}
HOLE_LAYER = {"confirmat": "DRILL_CONFIRMAT", "shelf_pin": "DRILL_SHELF_PIN", "hinge_cup": "POCKET_HINGE",
              "rod": "DRILL_ROD"}


def _local_pts(p: Panel, rotated: bool):
    """Cut outline in sheet orientation (rotation matches the hole transform)."""
    pts = p.outline2d()
    if rotated:
        return [(v, p.cut_size[0] - u) for u, v in pts]
    return pts


def _label_anchor(p: Panel, rotated: bool, w: float, h: float):
    if p.outline and p.holes:
        hole = p.holes[len(p.holes) // 2]
        return (hole.y, p.cut_size[0] - hole.x) if rotated else (hole.x, hole.y + 25)
    return w / 2, h / 2

SHEET_W, SHEET_H = 2440.0, 1220.0
KERF = 8.0     # spacing between parts (tool diameter + safety)
MARGIN = 15.0


def _new_doc():
    doc = ezdxf.new("R2010", setup=True)
    doc.units = ezdxf.units.MM
    for name, color in LAYERS.items():
        if name not in doc.layers:
            doc.layers.add(name, color=color)
    return doc


def _draw_part(msp, p: Panel, ox: float, oy: float, rotated: bool = False, label: bool = True):
    w, h = p.cut_size
    if rotated:
        w, h = h, w
    msp.add_lwpolyline([(ox + u, oy + v) for u, v in _local_pts(p, rotated)], close=True,
                       dxfattribs={"layer": "CUT_OUTSIDE"})
    for hole in p.holes:
        hx, hy = (hole.y, p.cut_size[0] - hole.x) if rotated else (hole.x, hole.y)
        msp.add_circle((ox + hx, oy + hy), hole.diameter / 2,
                       dxfattribs={"layer": HOLE_LAYER.get(hole.kind, "DRILL_CONFIRMAT")})
    if label:
        txt = f"{p.name}  {p.cut_size[0]:.0f}x{p.cut_size[1]:.0f}x{p.thickness:.0f}"
        size = max(6.0, min(25.0, min(w, h) / 8)) if not p.outline else 12.0
        lx, ly = _label_anchor(p, rotated, w, h)
        msp.add_text(txt, height=size, dxfattribs={"layer": "LABEL"}).set_placement(
            (ox + lx, oy + ly), align=TextEntityAlignment.MIDDLE_CENTER)


def part_dxf(p: Panel, path: Path) -> None:
    doc = _new_doc()
    msp = doc.modelspace()
    _draw_part(msp, p, 0, 0)
    w, h = p.cut_size
    dim = msp.add_linear_dim(base=(0, -40), p1=(0, 0), p2=(w, 0), dxfattribs={"layer": "DIM"})
    dim.render()
    dim = msp.add_linear_dim(base=(-40, 0), p1=(0, 0), p2=(0, h), angle=90, dxfattribs={"layer": "DIM"})
    dim.render()
    doc.saveas(path)


# ------------------------------------------------------------------ nesting
@dataclass
class Placed:
    panel: Panel
    sheet: int
    x: float
    y: float
    rotated: bool


def nest(panels: List[Panel], sheet_w=SHEET_W, sheet_h=SHEET_H) -> Tuple[List[Placed], int]:
    """Shelf (row) packing, largest parts first, rotation allowed. Grouped by thickness."""
    placed: List[Placed] = []
    sheet_index = 0
    by_t: dict = {}
    for p in panels:
        by_t.setdefault(p.thickness, []).append(p)
    for t in sorted(by_t, reverse=True):
        items = sorted(by_t[t], key=lambda p: max(p.cut_size) * min(p.cut_size), reverse=True)
        sheets: List[dict] = []  # each: {rows: [ {y, h, x} ], y_used}
        for p in items:
            cw, ch = p.cut_size
            usable_w, usable_h = sheet_w - 2 * MARGIN, sheet_h - 2 * MARGIN

            def per_sheet(w, h):
                if w > usable_w or h > usable_h:
                    return 0
                return int((usable_w + KERF) // (w + KERF)) * int((usable_h + KERF) // (h + KERF))

            # pick the orientation that fits more copies on a sheet; tie -> long edge along sheet length
            options = [(per_sheet(cw, ch), cw >= ch, cw, ch, False), (per_sheet(ch, cw), ch > cw, ch, cw, True)]
            _, _, w, h, rot = max(options)
            done = False
            for si, s in enumerate(sheets):
                for row in s["rows"]:
                    if h <= row["h"] + 0.01 and row["x"] + w <= sheet_w - MARGIN:
                        placed.append(Placed(p, s["index"], row["x"], row["y"], rot))
                        row["x"] += w + KERF
                        done = True
                        break
                if done:
                    break
                if s["y_used"] + h <= sheet_h - MARGIN:
                    row = {"y": s["y_used"], "h": h, "x": MARGIN + w + KERF}
                    s["rows"].append(row)
                    placed.append(Placed(p, s["index"], MARGIN, s["y_used"], rot))
                    s["y_used"] += h + KERF
                    done = True
                    break
            if not done:
                s = {"index": sheet_index, "rows": [], "y_used": MARGIN, "thickness": t}
                sheet_index += 1
                sheets.append(s)
                row = {"y": MARGIN, "h": h, "x": MARGIN + w + KERF}
                s["rows"].append(row)
                placed.append(Placed(p, s["index"], MARGIN, MARGIN, rot))
                s["y_used"] = MARGIN + h + KERF
    return placed, sheet_index


def sheets_dxf(placed: List[Placed], n_sheets: int, out_dir: Path) -> List[Path]:
    paths = []
    for s in range(n_sheets):
        doc = _new_doc()
        msp = doc.modelspace()
        msp.add_lwpolyline([(0, 0), (SHEET_W, 0), (SHEET_W, SHEET_H), (0, SHEET_H)], close=True,
                           dxfattribs={"layer": "SHEET"})
        items = [pl for pl in placed if pl.sheet == s]
        t = items[0].panel.thickness if items else 0
        msp.add_text(f"SHEET {s + 1}  {SHEET_W:.0f}x{SHEET_H:.0f}x{t:.0f}", height=20,
                     dxfattribs={"layer": "LABEL"}).set_placement((10, SHEET_H + 15))
        for pl in items:
            _draw_part(msp, pl.panel, pl.x, pl.y, pl.rotated)
        path = out_dir / f"sheet_{s + 1:02d}_{t:.0f}mm.dxf"
        doc.saveas(path)
        paths.append(path)
    return paths


def sheets_svg(placed: List[Placed], n_sheets: int) -> List[str]:
    out = []
    for s in range(n_sheets):
        items = [pl for pl in placed if pl.sheet == s]
        parts = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-10 -10 {SHEET_W + 20} {SHEET_H + 20}">',
                 f'<rect x="0" y="0" width="{SHEET_W}" height="{SHEET_H}" fill="#efe6d8" stroke="#8a7a66" stroke-width="3"/>']
        for pl in items:
            w, h = pl.panel.cut_size
            if pl.rotated:
                w, h = h, w
            y = SHEET_H - pl.y - h
            poly = " ".join(f"{pl.x + u:.1f},{SHEET_H - pl.y - v:.1f}" for u, v in _local_pts(pl.panel, pl.rotated))
            parts.append(f'<polygon points="{poly}" fill="{pl.panel.color}" fill-opacity="0.45" '
                         f'stroke="#c0392b" stroke-width="2"/>')
            for hole in pl.panel.holes:
                hx, hy = (hole.y, pl.panel.cut_size[0] - hole.x) if pl.rotated else (hole.x, hole.y)
                parts.append(f'<circle cx="{pl.x + hx:.1f}" cy="{SHEET_H - pl.y - hy:.1f}" r="{hole.diameter / 2:.1f}" '
                             f'fill="none" stroke="#2f6fdb" stroke-width="1.5"/>')
            fs = max(10, min(32, min(w, h) / 6)) if not pl.panel.outline else 14
            lx, ly = _label_anchor(pl.panel, pl.rotated, w, h)
            parts.append(f'<text x="{pl.x + lx:.1f}" y="{SHEET_H - pl.y - ly:.1f}" font-size="{fs:.0f}" text-anchor="middle" '
                         f'dominant-baseline="middle" font-family="sans-serif" fill="#2b2118">{_esc(pl.panel.name)}</text>')
        parts.append("</svg>")
        out.append("".join(parts))
    return out


def _esc(s: str) -> str:
    return s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


# --------------------------------------------------------------- drawings
def drawings_dxf(spec: FurnitureSpec, panels: List[Panel], path: Path) -> None:
    """Front, side and top orthographic views with overall dimensions (2D plans per section)."""
    doc = _new_doc()
    msp = doc.modelspace()
    gap = max(spec.width, spec.depth) * 0.4 + 200
    views = {
        "FRONT VIEW": (lambda p: (p.x, p.z, p.sx, p.sz), (0, 0), (spec.width, spec.height)),
        "SIDE VIEW": (lambda p: (p.y, p.z, p.sy, p.sz), (spec.width + gap, 0), (spec.depth, spec.height)),
        "TOP VIEW": (lambda p: (p.x, p.y, p.sx, p.sy), (0, spec.height + gap), (spec.width, spec.depth)),
    }
    for title, (proj, (ox, oy), (vw, vh)) in views.items():
        plane = {"FRONT VIEW": (0, 2), "SIDE VIEW": (1, 2), "TOP VIEW": (0, 1)}[title]
        for p in panels:
            a, b, w, h = proj(p)
            if p.outline and p.cut_axes() == plane:
                msp.add_lwpolyline([(ox + a + u, oy + b + v) for u, v in p.outline2d()], close=True,
                                   dxfattribs={"layer": "CUT_OUTSIDE"})
                continue
            msp.add_lwpolyline([(ox + a, oy + b), (ox + a + w, oy + b), (ox + a + w, oy + b + h), (ox + a, oy + b + h)],
                               close=True, dxfattribs={"layer": "CUT_OUTSIDE" if p.role != "back" else "SHEET"})
        msp.add_text(title, height=30, dxfattribs={"layer": "LABEL"}).set_placement((ox, oy - 120))
        msp.add_linear_dim(base=(ox, oy - 60), p1=(ox, oy), p2=(ox + vw, oy), dxfattribs={"layer": "DIM"}).render()
        msp.add_linear_dim(base=(ox - 60, oy), p1=(ox, oy), p2=(ox, oy + vh), angle=90,
                           dxfattribs={"layer": "DIM"}).render()
    msp.add_text(f"{spec.name}  |  {spec.width:.0f} x {spec.depth:.0f} x {spec.height:.0f} mm  |  {spec.material}",
                 height=35, dxfattribs={"layer": "LABEL"}).set_placement((0, -260))
    doc.saveas(path)


def cutlist_csv(panels: List[Panel], spec: FurnitureSpec) -> str:
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["#", "Part", "Section", "Role", "Length (mm)", "Width (mm)", "Thickness (mm)", "Material", "Holes"])
    for i, p in enumerate(panels, 1):
        L, W = p.cut_size
        w.writerow([i, p.name, p.section, p.role, f"{L:.1f}", f"{W:.1f}", f"{p.thickness:.1f}",
                    spec.material, len(p.holes)])
    ribs = [p for p in panels if p.role == "rib"]
    if ribs:
        rods = sum(1 for h in ribs[0].holes if h.kind == "rod")
        gap = (spec.width - len(ribs) * spec.thickness) / max(len(ribs) - 1, 1)
        w.writerow([])
        w.writerow(["Hardware", "Item", "", "", "Length (mm)", "Qty", "", "", "Note"])
        w.writerow(["", "M8 threaded rod", "", "", f"{spec.width + 20:.0f}", rods, "", "", "through all ribs, nut + washer each end"])
        w.writerow(["", "Spacer tube Ø14/8.5", "", "", f"{gap:.1f}", rods * (len(ribs) - 1), "", "", "between neighbouring ribs"])
    return buf.getvalue()


def export_cnc(spec: FurnitureSpec, panels: List[Panel], out_dir: Path) -> dict:
    parts_dir = out_dir / "cnc" / "parts"
    sheets_dir = out_dir / "cnc" / "sheets"
    parts_dir.mkdir(parents=True, exist_ok=True)
    sheets_dir.mkdir(parents=True, exist_ok=True)
    for i, p in enumerate(panels, 1):
        safe = "".join(c if c.isalnum() else "_" for c in p.name)
        part_dxf(p, parts_dir / f"{i:02d}_{p.section}_{safe}.dxf")
    placed, n = nest(panels)
    sheets_dxf(placed, n, sheets_dir)
    svgs = sheets_svg(placed, n)
    for i, svg in enumerate(svgs, 1):
        (sheets_dir / f"sheet_{i:02d}.svg").write_text(svg)
    drawings_dxf(spec, panels, out_dir / "cnc" / "drawings_front_side_top.dxf")
    (out_dir / "cnc" / "cut_list.csv").write_text(cutlist_csv(panels, spec))
    usable = (SHEET_W - 2 * MARGIN, SHEET_H - 2 * MARGIN)
    oversize = [p.name for p in panels
                if not ((max(p.cut_size) <= usable[0] and min(p.cut_size) <= usable[1]))]
    total_area = sum(p.cut_size[0] * p.cut_size[1] for p in panels) / 1e6
    return {"sheets": n, "parts": len(panels), "panel_area_m2": round(total_area, 2),
            "yield_pct": round(100 * total_area / max(n * SHEET_W * SHEET_H / 1e6, 1e-9), 1),
            "oversize_parts": oversize}
