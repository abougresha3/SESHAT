"""3D outputs for Rhino/Grasshopper, SketchUp and 3ds Max."""
from __future__ import annotations

import json
from pathlib import Path
from typing import List
from xml.sax.saxutils import escape

import rhino3dm

from ..geometry import Panel
from ..spec import FurnitureSpec
from .ghx import ghx_definition


def _rgb(hexcol: str):
    h = hexcol.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() else "_" for c in name)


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
        attr = rhino3dm.ObjectAttributes()
        attr.Name = p.name
        attr.LayerIndex = layer_idx[p.role]
        attr.SetUserString("section", p.section)
        attr.SetUserString("cut_size", f"{p.cut_size[0]:.1f} x {p.cut_size[1]:.1f} x {p.thickness:.1f}")
        _rhino_add_part(model, p, attr)
    # flat CNC outlines laid out beside the model
    ox = spec.width + 500
    cursor_y = 0.0
    for p in panels:
        w, h = p.cut_size
        pts = rhino3dm.Point3dList()
        for u, v in p.outline2d() + [p.outline2d()[0]]:
            pts.Add(ox + u, cursor_y + v, 0)
        attr = rhino3dm.ObjectAttributes()
        attr.Name = f"CUT {p.name}"
        attr.LayerIndex = layer_idx["CNC_LAYOUT"]
        model.Objects.AddCurve(rhino3dm.PolylineCurve(pts), attr)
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
    ghx = out_dir / "rhino" / f"{_safe(spec.name)}.ghx"
    ghx.write_text(ghx_definition(spec, panels, out_dir.name, ghx.name), encoding="utf-8")
    return [p3dm, ghx, gh]


def _rhino_add_part(model, p: Panel, attr) -> None:
    if not p.outline:
        bbox = rhino3dm.BoundingBox(rhino3dm.Point3d(p.x, p.y, p.z),
                                    rhino3dm.Point3d(p.x + p.sx, p.y + p.sy, p.z + p.sz))
        model.Objects.AddBrep(rhino3dm.Brep.CreateFromBoundingBox(bbox), attr)
        return
    a, b = p.cut_axes()
    origin = (p.x, p.y, p.z)
    pts = rhino3dm.Point3dList()
    for u, v in p.outline2d() + [p.outline2d()[0]]:
        c = [0.0, 0.0, 0.0]
        c[a], c[b], c[p.axis] = origin[a] + u, origin[b] + v, origin[p.axis]
        pts.Add(*c)
    ext = rhino3dm.Extrusion.Create(rhino3dm.PolylineCurve(pts), p.thickness, True)
    if ext is None:
        verts, tris = p.mesh()
        m = rhino3dm.Mesh()
        for v in verts:
            m.Vertices.Add(*v)
        for t in tris:
            m.Faces.AddFace(*t)
        m.Normals.ComputeNormals()
        model.Objects.AddMesh(m, attr)
        return
    bb = ext.GetBoundingBox()
    lo = (bb.Min.X, bb.Min.Y, bb.Min.Z)[p.axis]
    if abs(lo - origin[p.axis]) > 0.01:  # extruded the wrong way: shift onto the panel's slot
        mv = [0.0, 0.0, 0.0]
        mv[p.axis] = origin[p.axis] - lo
        ext.Translate(rhino3dm.Vector3d(*mv))
    model.Objects.AddExtrusion(ext, attr)


def _mini(p: Panel) -> dict:
    d = {"n": p.name, "r": p.role, "s": p.section, "b": [p.x, p.y, p.z, p.sx, p.sy, p.sz], "a": p.axis,
         "h": [[h.x, h.y, h.diameter] for h in p.holes]}
    if p.outline:
        d["o"] = [[round(u, 1), round(v, 1)] for u, v in p.outline]
    return d


GH_TEMPLATE = '''"""
Seshat - Grasshopper component for: __NAME__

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
    dims = [sx, sy, sz]
    ax = [i for i in range(3) if i != p["a"]]
    w, h = dims[ax[0]], dims[ax[1]]
    outline = p.get("o") or [[0, 0], [w, 0], [w, h], [0, h]]
    org = [x + dx, y + dy, z + dz]

    def to3d(u, v, wv=0.0):
        c = [0.0, 0.0, 0.0]
        c[ax[0]], c[ax[1]], c[p["a"]] = org[ax[0]] + u, org[ax[1]] + v, org[p["a"]] + wv
        return rg.Point3d(c[0], c[1], c[2])

    crv = rg.PolylineCurve([to3d(u, v) for u, v in outline + [outline[0]]])
    vec = [0.0, 0.0, 0.0]
    vec[p["a"]] = dims[p["a"]]
    brep = rg.Surface.CreateExtrusion(crv, rg.Vector3d(vec[0], vec[1], vec[2])).ToBrep()
    capped = brep.CapPlanarHoles(0.01)
    breps.append(capped or brep)
    names.append(p["n"])
    if layout:
        ox = cx * 2.0 + 500.0
        cut_curves.append(rg.PolylineCurve([rg.Point3d(ox + u, yoff + v, 0) for u, v in outline + [outline[0]]]))
        for hx, hy, d in p["h"]:
            holes.append(rg.Circle(rg.Point3d(ox + hx, yoff + hy, 0), d / 2.0).ToNurbsCurve())
        yoff += h + 40.0
'''


# ---------------------------------------------------------------- SketchUp
def export_sketchup(spec: FurnitureSpec, panels: List[Panel], out_dir: Path) -> List[Path]:
    d = out_dir / "sketchup"
    d.mkdir(parents=True, exist_ok=True)
    lines = [
        "# Seshat - SketchUp Ruby builder",
        f"# {spec.name}  {spec.width:.0f} x {spec.depth:.0f} x {spec.height:.0f} mm",
        "# Run: Extensions > Developer > Ruby Console, then:  load 'C:/path/to/this_file.rb'",
        "# Then File > Save As to obtain the .skp file.",
        "model = Sketchup.active_model",
        f"model.start_operation('Seshat: {spec.name}', true)",
        "ents = model.active_entities",
        f"root = ents.add_group",
        f"root.name = {json.dumps(spec.name)}",
        "def ff_material(model, name, rgb)",
        "  m = model.materials[name] || model.materials.add(name)",
        "  m.color = Sketchup::Color.new(*rgb)",
        "  m",
        "end",
        "# pts: outline of the part's base face in mm (world XYZ); dir: unit vector of the thickness axis",
        "def ff_part(parent, name, pts, dir, thick, mat)",
        "  g = parent.entities.add_group",
        "  g.name = name",
        "  f = g.entities.add_face(pts.map { |p| Geom::Point3d.new(p[0].mm, p[1].mm, p[2].mm) })",
        "  f.reverse! if f.normal.dot(Geom::Vector3d.new(*dir)) < 0",
        "  f.pushpull(thick.mm)",
        "  g.material = mat",
        "  g",
        "end",
    ]
    for role in sorted({p.role for p in panels}):
        col = next(p.color for p in panels if p.role == role)
        lines.append(f"mat_{role} = ff_material(model, 'FF_{role}', {list(_rgb(col))})")
    for p in panels:
        verts, _ = p.mesh()
        base = verts[:len(p.outline2d())]
        d3 = [0, 0, 0]
        d3[p.axis] = 1
        pts = "[" + ",".join(f"[{x:g},{y:g},{z:g}]" for x, y, z in base) + "]"
        lines.append(f"ff_part(root, {json.dumps(p.name)}, {pts}, {d3}, {p.thickness:g}, mat_{p.role})")
    lines += ["model.commit_operation", "Sketchup.active_model.active_view.zoom_extents", "puts 'Seshat model built.'"]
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
        verts, tri_idx = p.mesh()
        pos = " ".join(f"{v:.3f}" for pt in verts for v in pt)
        tris = [k for t in tri_idx for k in t]
        gid = f"g{i}"
        geoms.append(
            f'<geometry id="{gid}" name="{escape(p.name)}"><mesh>'
            f'<source id="{gid}-pos"><float_array id="{gid}-arr" count="{len(verts) * 3}">{pos}</float_array>'
            f'<technique_common><accessor source="#{gid}-arr" count="{len(verts)}" stride="3">'
            f'<param name="X" type="float"/><param name="Y" type="float"/><param name="Z" type="float"/>'
            f'</accessor></technique_common></source>'
            f'<vertices id="{gid}-vtx"><input semantic="POSITION" source="#{gid}-pos"/></vertices>'
            f'<triangles material="m" count="{len(tri_idx)}"><input semantic="VERTEX" source="#{gid}-vtx" offset="0"/>'
            f'<p>{" ".join(map(str, tris))}</p></triangles></mesh></geometry>')
        nodes.append(
            f'<node id="n{i}" name="{escape(p.name)}"><instance_geometry url="#{gid}"><bind_material>'
            f'<technique_common><instance_material symbol="m" target="#mat-{p.role}"/></technique_common>'
            f'</bind_material></instance_geometry></node>')
    return (
        '<?xml version="1.0" encoding="utf-8"?>\n'
        '<COLLADA xmlns="http://www.collada.org/2005/11/COLLADASchema" version="1.4.1">'
        '<asset><contributor><authoring_tool>Seshat</authoring_tool></contributor>'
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
        "-- Seshat - 3ds Max MAXScript builder",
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
        if p.outline:  # curved part: explicit editable mesh (MAXScript faces are 1-based)
            verts, tris = p.mesh()
            vs = ",".join(f"[{x:g},{y:g},{z:g}]" for x, y, z in verts)
            fs = ",".join(f"[{a + 1},{b + 1},{c + 1}]" for a, b, c in tris)
            ms.append(f"b = mesh name:{json.dumps(p.name)} vertices:#({vs}) faces:#({fs}) material:mat_{p.role}")
            ms.append("meshop.autoSmooth b #{1..b.numfaces} 30.0; update b")
        else:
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
    lines = [f"# Seshat - {spec.name} (units: mm, Z up)", f"mtllib {_safe(spec.name)}.mtl"]
    mtl = []
    for role in sorted({p.role for p in panels}):
        r, g, b = (c / 255 for c in _rgb(next(p.color for p in panels if p.role == role)))
        mtl.append(f"newmtl {role}\nKd {r:.3f} {g:.3f} {b:.3f}\nKa 0 0 0\n")
    vi = 1
    for p in panels:
        lines.append(f"o {_safe(p.name)}")
        lines.append(f"usemtl {p.role}")
        verts, tris = p.mesh()
        for pt in verts:
            lines.append("v {:.3f} {:.3f} {:.3f}".format(*pt))
        for t in tris:
            lines.append("f " + " ".join(str(vi + k) for k in t))
        vi += len(verts)
    return "\n".join(lines) + "\n", "\n".join(mtl)
