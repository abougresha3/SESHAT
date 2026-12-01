"""Spec -> panels -> all export files + thumbnail, stored under storage/designs/<id>/."""
from __future__ import annotations

import io
import shutil
import zipfile
from pathlib import Path
from typing import List

from .db import STORAGE
from .exporters.cnc import export_cnc, nest, sheets_svg
from .exporters.models3d import export_3dsmax, export_rhino, export_sketchup
from .geometry import Panel, build_panels
from .spec import FurnitureSpec

EXPORTERS = {"rhino": export_rhino, "sketchup": export_sketchup, "3dsmax": export_3dsmax}


def design_dir(design_id: int) -> Path:
    return STORAGE / "designs" / str(design_id)


def build(spec: FurnitureSpec, design_id: int, formats: List[str]) -> dict:
    panels = build_panels(spec)
    out = design_dir(design_id)
    for sub in ("rhino", "sketchup", "3dsmax", "cnc"):
        shutil.rmtree(out / sub, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)
    stats = export_cnc(spec, panels, out)
    for f in formats:
        if f in EXPORTERS:
            EXPORTERS[f](spec, panels, out)
    (out / "spec.json").write_text(spec.model_dump_json(indent=2))
    return {"panels": [p.to_dict() for p in panels], "stats": stats, "thumbnail": thumbnail_svg(panels)}


def sheet_previews(panels_json: list) -> List[str]:
    panels = [_panel_from_dict(d) for d in panels_json]
    placed, n = nest(panels)
    return sheets_svg(placed, n)


def _panel_from_dict(d: dict) -> Panel:
    from .geometry import Hole
    return Panel(d["name"], d["role"], d["x"], d["y"], d["z"], d["sx"], d["sy"], d["sz"], d["axis"],
                 d.get("section", "main"), [Hole(**h) for h in d.get("holes", [])], d.get("finish", "#c8a27a"),
                 d.get("outline"))


def zip_bundle(design_id: int, what: str) -> bytes:
    root = design_dir(design_id)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        targets = ["rhino", "sketchup", "3dsmax", "cnc"] if what == "all" else [what]
        for t in targets:
            base = root / t
            if not base.exists():
                continue
            for f in sorted(base.rglob("*")):
                if f.is_file():
                    z.write(f, f.relative_to(root))
        if (root / "spec.json").exists():
            z.write(root / "spec.json", "spec.json")
    return buf.getvalue()


def thumbnail_svg(panels: List[Panel], size: int = 360) -> str:
    """Cabinet-oblique projection with flat shading - cheap, crisp library thumbnails."""
    k = 0.5  # depth foreshortening
    c, s = 0.7071, 0.7071

    def proj(x, y, z):
        return x + k * y * c, -(z + k * y * s)

    polys = []
    for p in sorted([q for q in panels if q.outline], key=lambda q: q.x):
        # curved parts: draw the hidden face darker, then the visible face; ribs stack left to right
        a, b = p.cut_axes()
        for w, shade in ((0.0, 0.62), (p.thickness, 0.98)):
            pts = []
            for u, v in p.outline2d():
                wp = [p.x, p.y, p.z]
                wp[a] += u
                wp[b] += v
                wp[p.axis] += w
                pts.append(proj(*wp))
            polys.append((pts, _shade(p.color, shade)))
    for p in sorted([q for q in panels if not q.outline], key=lambda p: (-(p.y + p.sy), p.z, p.x)):
        x0, y0, z0 = p.x, p.y, p.z
        x1, y1, z1 = p.x + p.sx, p.y + p.sy, p.z + p.sz
        faces = [
            ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], 1.08),  # top
            ([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], 0.78),  # right
            ([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], 0.95),  # front
        ]
        for pts, shade in faces:
            polys.append(([proj(*pt) for pt in pts], _shade(p.color, shade)))
    xs = [x for poly, _ in polys for x, _ in poly]
    ys = [y for poly, _ in polys for _, y in poly]
    minx, maxx, miny, maxy = min(xs), max(xs), min(ys), max(ys)
    pad = max(maxx - minx, maxy - miny) * 0.06
    vb = f"{minx - pad:.0f} {miny - pad:.0f} {maxx - minx + 2 * pad:.0f} {maxy - miny + 2 * pad:.0f}"
    sw = max(maxx - minx, maxy - miny) / 400
    body = "".join(
        f'<polygon points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in poly)}" fill="{col}" stroke="#3b2f25" '
        f'stroke-width="{sw:.2f}" stroke-linejoin="round"/>' for poly, col in polys)
    return f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{vb}" width="{size}" height="{size}">{body}</svg>'


def _shade(hexcol: str, f: float) -> str:
    h = hexcol.lstrip("#")
    r, g, b = (min(255, int(int(h[i:i + 2], 16) * f)) for i in (0, 2, 4))
    return f"#{r:02x}{g:02x}{b:02x}"
