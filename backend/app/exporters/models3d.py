"""3D outputs for Rhino/Grasshopper, SketchUp and 3ds Max."""
from __future__ import annotations

import json
from pathlib import Path
from typing import List
from xml.sax.saxutils import escape

import rhino3dm

from ..geometry import Panel
from ..spec import FurnitureSpec


def _rgb(hexcol: str):
    h = hexcol.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in name)


def _box_corners(p: Panel):
    x0, y0, z0 = p.x, p.y, p.z
    x1, y1, z1 = p.x + p.sx, p.y + p.sy, p.z + p.sz
    return [(x0, y0, z0), (x1, y0, z0), (x1, y1, z0), (x0, y1, z0),
            (x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)]


QUADS = [(0, 3, 2, 1), (4, 5, 6, 7), (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6), (3, 0, 4, 7)]


# ------------------------------------------------------------------ Rhino
def export_rhino(spec: FurnitureSpec, panels: List[Panel], out_dir: Path) -> List[Path]:
    model = rhino3dm.File3dm()
    model.Settings.ModelUnitSystem = rhino3dm.UnitSystem.Millimeters
    layer_idx = {}
    for role in sorted({p.role for p in panels}) + ["CNC_LAYOUT"]:
        layer = rhino3dm.Layer()
        layer.Name = role
        r, g, b = _rgb(panels[0].color if role == "CNC_LAYOUT" else next(p.color for p in panels if p.role == role))
        layer.Color = (r, g, b, 255) if role != "CNC_LAYOUT" else (200, 40, 40, 255)
        layer_idx[role] = model.Layers.Add(layer)
    for p in panels:
        bbox = rhino3dm.BoundingBox(rhino3dm.Point3d(p.x, p.y, p.z),
                                    rhino3dm.Point3d(p.x + p.sx, p.y + p.sy, p.z + p.sz))
        brep = rhino3dm.Brep.CreateFromBoundingBox(bbox)
        attr = rhino3dm.ObjectAttributes()
        attr.Name = p.name
        attr.LayerIndex = layer_idx[p.role]
        attr.SetUserString("section", p.section)
        attr.SetUserString("cut_size", f"{p.cut_size[0]:.1f} x {p.cut_size[1]:.1f} x {p.thickness:.1f}")
        model.Objects.AddBrep(brep, attr)
    # flat CNC outlines laid out beside the model
    ox = spec.width + 500
    cursor_y = 0.0
    for p in panels:
        w, h = p.cut_size
        pts = [rhino3dm.Point3d(ox, cursor_y, 0), rhino3dm.Point3d(ox + w, cursor_y, 0),
               rhino3dm.Point3d(ox + w, cursor_y + h, 0), rhino3dm.Point3d(ox, cursor_y + h, 0),
               rhino3dm.Point3d(ox, cursor_y, 0)]
        attr = rhino3dm.ObjectAttributes()
        attr.Name = f"CUT {p.name}"
        attr.LayerIndex = layer_idx["CNC_LAYOUT"]
        model.Objects.AddPolyline(rhino3dm.Point3dList(pts) if hasattr(rhino3dm, "Point3dList") else pts, attr)
        for hole in p.holes:
            model.Objects.AddCircle(rhino3dm.Circle(rhino3dm.Point3d(ox + hole.x, cursor_y + hole.y, 0),
                                                    hole.diameter / 2), attr)
        cursor_y += h + 40
    p3dm = out_dir / "rhino" / f"{_safe(spec.name)}.3dm"
    p3dm.parent.mkdir(parents=True, exist_ok=True)
    model.Write(str(p3dm), 7)
    gh = out_dir / "rhino" / f"{_safe(spec.name)}_grasshopper.py"
    gh.write_text(GH_TEMPLATE.replace("__PANELS__", json.dumps([_mini(p) for p in panels], indent=1))
                  .replace("__NAME__", spec.name))
    return [p3dm, gh]


def _mini(p: Panel) -> dict:
    return {"n": p.name, "r": p.role, "s": p.section, "b": [p.x, p.y, p.z, p.sx, p.sy, p.sz], "a": p.axis,
            "h": [[h.x, h.y, h.diameter] for h in p.holes]}


GH_TEMPLATE = '''"""
FormForge AI - Grasshopper component for: __NAME__

Paste into a GhPython / Python 3 Script component (Rhino 7 or 8).
Inputs  (add with ZUI '+'):  explode (float, 0..1)   layout (bool)   section (str, optional filter)
Outputs: breps, names, cut_curves, holes
"""
import Rhino.Geometry as rg

PANELS = __PANELS__

try:
    explode
except NameError:
    explode = 0.0
try:
    layout
except NameError:
    layout = False
try:
    section
except NameError:
    section = None

ex = float(explode or 0.0)
cx = max(p["b"][0] + p["b"][3] for p in PANELS) / 2.0
cy = max(p["b"][1] + p["b"][4] for p in PANELS) / 2.0
cz = max(p["b"][2] + p["b"][5] for p in PANELS) / 2.0

breps, names, cut_curves, holes = [], [], [], []
yoff = 0.0
for p in PANELS:
    if section and p["s"] != section:
        continue
    x, y, z, sx, sy, sz = p["b"]
    dx = ((x + sx / 2.0) - cx) * ex
    dy = ((y + sy / 2.0) - cy) * ex
    dz = ((z + sz / 2.0) - cz) * ex
    box = rg.BoundingBox(rg.Point3d(x + dx, y + dy, z + dz), rg.Point3d(x + sx + dx, y + sy + dy, z + sz + dz))
    breps.append(rg.Brep.CreateFromBox(box))
    names.append(p["n"])
    if layout:
        dims = [sx, sy, sz]
        ax = [i for i in range(3) if i != p["a"]]
        w, h = dims[ax[0]], dims[ax[1]]
        ox = cx * 2.0 + 500.0
        cut_curves.append(rg.Rectangle3d(rg.Plane(rg.Point3d(ox, yoff, 0), rg.Vector3d.ZAxis), w, h).ToNurbsCurve())
        for hx, hy, d in p["h"]:
            holes.append(rg.Circle(rg.Point3d(ox + hx, yoff + hy, 0), d / 2.0).ToNurbsCurve())
        yoff += h + 40.0
'''


# ---------------------------------------------------------------- SketchUp
def export_sketchup(spec: FurnitureSpec, panels: List[Panel], out_dir: Path) -> List[Path]:
    d = out_dir / "sketchup"
    d.mkdir(parents=True, exist_ok=True)
    lines = [
        "# FormForge AI - SketchUp Ruby builder",
        f"# {spec.name}  {spec.width:.0f} x {spec.depth:.0f} x {spec.height:.0f} mm",
        "# Run: Extensions > Developer > Ruby Console, then:  load 'C:/path/to/this_file.rb'",
        "# Then File > Save As to obtain the .skp file.",
        "model = Sketchup.active_model",
        f"model.start_operation('FormForge: {spec.name}', true)",
        "ents = model.active_entities",
        f"root = ents.add_group",
        f"root.name = {json.dumps(spec.name)}",
        "def ff_material(model, name, rgb)",
        "  m = model.materials[name] || model.materials.add(name)",
        "  m.color = Sketchup::Color.new(*rgb)",
        "  m",
        "end",
        "def ff_panel(parent, name, x, y, z, sx, sy, sz, mat)",
        "  g = parent.entities.add_group",
        "  g.name = name",
        "  pts = [[x.mm, y.mm, z.mm], [(x+sx).mm, y.mm, z.mm], [(x+sx).mm, (y+sy).mm, z.mm], [x.mm, (y+sy).mm, z.mm]]",
        "  f = g.entities.add_face(pts)",
        "  f.reverse! if f.normal.z < 0",
        "  f.pushpull(sz.mm)",
        "  g.material = mat",
        "  g",
        "end",
    ]
    for role in sorted({p.role for p in panels}):
        col = next(p.color for p in panels if p.role == role)
        lines.append(f"mat_{role} = ff_material(model, 'FF_{role}', {list(_rgb(col))})")
    for p in panels:
        lines.append(f"ff_panel(root, {json.dumps(p.name)}, {p.x}, {p.y}, {p.z}, {p.sx}, {p.sy}, {p.sz}, mat_{p.role})")
    lines += ["model.commit_operation", "Sketchup.active_model.active_view.zoom_extents", "puts 'FormForge model built.'"]
    rb = d / f"{_safe(spec.name)}_sketchup.rb"
    rb.write_text("\n".join(lines) + "\n")
    dae = d / f"{_safe(spec.name)}.dae"
    dae.write_text(_collada(spec, panels))
    return [rb, dae]


def _collada(spec: FurnitureSpec, panels: List[Panel]) -> str:
    roles = sorted({p.role for p in panels})
    eff, mats, geoms, nodes = [], [], [], []
    for r in roles:
        rr, gg, bb = (c / 255 for c in _rgb(next(p.color for p in panels if p.role == r)))
        eff.append(f'<effect id="fx-{r}"><profile_COMMON><technique sid="common"><lambert><diffuse>'
                   f'<color>{rr:.3f} {gg:.3f} {bb:.3f} 1</color></diffuse></lambert></technique></profile_COMMON></effect>')
        mats.append(f'<material id="mat-{r}" name="{r}"><instance_effect url="#fx-{r}"/></material>')
    for i, p in enumerate(panels):
        c = _box_corners(p)
        pos = " ".join(f"{v:.3f}" for pt in c for v in pt)
        tris = []
        for a, b, cc, dd in QUADS:
            tris += [a, b, cc, a, cc, dd]
        gid = f"g{i}"
        geoms.append(
            f'<geometry id="{gid}" name="{escape(p.name)}"><mesh>'
            f'<source id="{gid}-pos"><float_array id="{gid}-arr" count="24">{pos}</float_array>'
            f'<technique_common><accessor source="#{gid}-arr" count="8" stride="3">'
            f'<param name="X" type="float"/><param name="Y" type="float"/><param name="Z" type="float"/>'
            f'</accessor></technique_common></source>'
            f'<vertices id="{gid}-vtx"><input semantic="POSITION" source="#{gid}-pos"/></vertices>'
            f'<triangles material="m" count="12"><input semantic="VERTEX" source="#{gid}-vtx" offset="0"/>'
            f'<p>{" ".join(map(str, tris))}</p></triangles></mesh></geometry>')
        nodes.append(
            f'<node id="n{i}" name="{escape(p.name)}"><instance_geometry url="#{gid}"><bind_material>'
            f'<technique_common><instance_material symbol="m" target="#mat-{p.role}"/></technique_common>'
            f'</bind_material></instance_geometry></node>')
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1">'
        '<asset><contributor><authoring_tool>FormForge AI</authoring_tool></contributor>'
        '<unit name="millimeter" meter="0.001"/><up_axis>Z_UP</up_axis></asset>'
        f'<library_effects>{"".join(eff)}</library_effects>'
        f'<library_materials>{"".join(mats)}</library_materials>'
        f'<library_geometries>{"".join(geoms)}</library_geometries>'
        f'<library_visual_scenes><visual_scene id="scene" name="{escape(spec.name)}">{"".join(nodes)}</visual_scene>'
        '</library_visual_scenes><scene><instance_visual_scene url="#scene"/></scene></COLLADA>')


# ---------------------------------------------------------------- 3ds Max
def export_3dsmax(spec: FurnitureSpec, panels: List[Panel], out_dir: Path) -> List[Path]:
    d = out_dir / "3dsmax"
    d.mkdir(parents=True, exist_ok=True)
    ms = [
        "-- FormForge AI - 3ds Max MAXScript builder",
        f"-- {spec.name}  {spec.width:.0f} x {spec.depth:.0f} x {spec.height:.0f} mm",
        "-- Run: Scripting > Run Script...  (then File > Save As to get the .max file)",
        "units.SystemType = #Millimeters",
        "units.DisplayType = #Metric",
        "units.MetricType = #Millimeters",
        "ffObjs = #()",
    ]
    for role in sorted({p.role for p in panels}):
        r, g, b = _rgb(next(p.color for p in panels if p.role == role))
        ms.append(f"mat_{role} = PhysicalMaterial name:\"FF_{role}\" base_color:(color {r} {g} {b})")
    for p in panels:
        cx, cy = p.x + p.sx / 2, p.y + p.sy / 2
        ms.append(f"b = Box name:{json.dumps(p.name)} width:{p.sx} length:{p.sy} height:{p.sz} "
                  f"pos:[{cx},{cy},{p.z}] material:mat_{p.role}")
        ms.append(f"setUserProp b \"section\" \"{p.section}\"; append ffObjs b")
    ms += [f"group ffObjs name:{json.dumps(spec.name)}", "max zoomext sel all",
           "-- saveMaxFile ((getDir #scene) + \"\\\\" + _safe(spec.name) + ".max\")"]
    msp = d / f"{_safe(spec.name)}_3dsmax.ms"
    msp.write_text("\n".join(ms) + "\n")
    obj, mtl = _obj(spec, panels)
    po = d / f"{_safe(spec.name)}.obj"
    po.write_text(obj)
    (d / f"{_safe(spec.name)}.mtl").write_text(mtl)
    return [msp, po]


def _obj(spec: FurnitureSpec, panels: List[Panel]):
    lines = [f"# FormForge AI - {spec.name} (units: mm, Z up)", f"mtllib {_safe(spec.name)}.mtl"]
    mtl = []
    for role in sorted({p.role for p in panels}):
        r, g, b = (c / 255 for c in _rgb(next(p.color for p in panels if p.role == role)))
        mtl.append(f"newmtl {role}\nKd {r:.3f} {g:.3f} {b:.3f}\nKa 0 0 0\n")
    vi = 1
    for p in panels:
        lines.append(f"o {_safe(p.name)}")
        lines.append(f"usemtl {p.role}")
        for pt in _box_corners(p):
            lines.append("v {:.3f} {:.3f} {:.3f}".format(*pt))
        for q in QUADS:
            lines.append("f " + " ".join(str(vi + k) for k in q))
        vi += 8
    return "\n".join(lines) + "\n", "\n".join(mtl)
