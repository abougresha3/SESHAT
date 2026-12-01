"""Grasshopper definition (.ghx) that opens ready to run in Rhino 7/8.

The file holds a GhPython Script component with the design embedded, wired to an
Explode slider, a Flat-CNC-layout toggle and a Bake-to-Rhino toggle, plus a panel
showing a live summary and an instructions panel. The XML layout mirrors archives
written by Grasshopper's own GH_IO library (chunk/item names, type codes, counts).
The script is IronPython 2.7 compatible (GhPython) and also runs in Rhino 8.
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone
from typing import List
from xml.sax.saxutils import escape

from ..geometry import Panel
from ..spec import FurnitureSpec

# Grasshopper type ids, as found in GH_IO archives
GHPYTHON = "410755b1-224a-4c1e-a407-bf32fb45ea7e"
SLIDER = "57da07bd-ecab-415d-9d86-af36d7073abc"
TOGGLE = "2e78987b-9dfb-42a2-8b76-3923ac8bd91a"
PANEL = "59e0b89a-e487-49f8-bab8-b5bab16be14c"
PY_IN = "84fa917c-1ed8-4db3-8be1-7bdc4a6495a2"
PY_OUT = "8ec86459-bf01-4409-baee-174d0d2b13d0"
HINT_NONE = "87f87f55-5b71-41f4-8aea-21d494016f81"
HINT_BOOL = "d60527f5-b5af-4ef6-8970-5f96fe412559"
HINT_STR = "37261734-eec7-4f50-b6a8-b8d1f3c4396b"

TYPES = {"bool": ("gh_bool", 1), "int": ("gh_int32", 3), "single": ("gh_single", 5), "double": ("gh_double", 6),
         "date": ("gh_date", 8), "guid": ("gh_guid", 9), "string": ("gh_string", 10), "point": ("gh_drawing_point", 30),
         "pointf": ("gh_drawing_pointf", 31), "size": ("gh_drawing_size", 32), "rectf": ("gh_drawing_rectanglef", 35),
         "color": ("gh_drawing_color", 36), "version": ("gh_version", 80)}

GH_SCRIPT = r'''# Seshat - Grasshopper definition for: __NAME__
# Inputs : explode (0..1)  layout (flat CNC layout)  bake (add solids to Rhino on layers)  section (optional filter)
# Outputs: breps, names, cut_curves, holes, info
import Rhino
import Rhino.Geometry as rg
import scriptcontext as sc
import System

DESIGN = __DESIGN__
PANELS = __PANELS__
ROLE_COLORS = __COLORS__


def _inp(name, default):
    v = globals().get(name, None)
    return default if v is None else v


ex = float(_inp("explode", 0.0) or 0.0)
show_layout = bool(_inp("layout", False))
do_bake = bool(_inp("bake", False))
only = _inp("section", None)
only = str(only).strip() if only is not None else ""

cx = max(p["b"][0] + p["b"][3] for p in PANELS) / 2.0
cy = max(p["b"][1] + p["b"][4] for p in PANELS) / 2.0
cz = max(p["b"][2] + p["b"][5] for p in PANELS) / 2.0

breps, names, cut_curves, holes = [], [], [], []
roles = []
yoff = 0.0
for p in PANELS:
    if only and p["s"] != only:
        continue
    x, y, z, sx, sy, sz = p["b"]
    dims = [sx, sy, sz]
    ax = [i for i in range(3) if i != p["a"]]
    w, h = dims[ax[0]], dims[ax[1]]
    outline = p.get("o") or [[0, 0], [w, 0], [w, h], [0, h]]
    org = [x + ((x + sx / 2.0) - cx) * ex, y + ((y + sy / 2.0) - cy) * ex, z + ((z + sz / 2.0) - cz) * ex]
    pts = []
    for u, v in outline + [outline[0]]:
        c = [0.0, 0.0, 0.0]
        c[ax[0]] = org[ax[0]] + u
        c[ax[1]] = org[ax[1]] + v
        c[p["a"]] = org[p["a"]]
        pts.append(rg.Point3d(c[0], c[1], c[2]))
    vec = [0.0, 0.0, 0.0]
    vec[p["a"]] = dims[p["a"]]
    srf = rg.Surface.CreateExtrusion(rg.PolylineCurve(pts), rg.Vector3d(vec[0], vec[1], vec[2]))
    brep = srf.ToBrep()
    capped = brep.CapPlanarHoles(0.01)
    breps.append(capped if capped else brep)
    names.append(p["n"])
    roles.append(p["r"])
    if show_layout:
        ox = cx * 2.0 + 500.0
        cut_curves.append(rg.PolylineCurve([rg.Point3d(ox + u, yoff + v, 0) for u, v in outline + [outline[0]]]))
        for hx, hy, d in p["h"]:
            holes.append(rg.Circle(rg.Point3d(ox + hx, yoff + hy, 0), d / 2.0).ToNurbsCurve())
        yoff += h + 40.0

key = "seshat_baked_" + DESIGN["id"]
if do_bake and not sc.sticky.get(key, False):
    rdoc = Rhino.RhinoDoc.ActiveDoc
    root = rdoc.Layers.FindByFullPath("Seshat", -1)
    if root < 0:
        lay = Rhino.DocObjects.Layer()
        lay.Name = "Seshat"
        root = rdoc.Layers.Add(lay)
    root_id = rdoc.Layers[root].Id

    def layer_for(name, rgb):
        idx = rdoc.Layers.FindByFullPath("Seshat::" + name, -1)
        if idx < 0:
            lay = Rhino.DocObjects.Layer()
            lay.Name = name
            lay.ParentLayerId = root_id
            lay.Color = System.Drawing.Color.FromArgb(rgb[0], rgb[1], rgb[2])
            idx = rdoc.Layers.Add(lay)
        return idx

    for brep, nm, role in zip(breps, names, roles):
        attr = Rhino.DocObjects.ObjectAttributes()
        attr.Name = nm
        attr.LayerIndex = layer_for(role, ROLE_COLORS.get(role, [200, 162, 122]))
        rdoc.Objects.AddBrep(brep, attr)
    if show_layout:
        cnc = layer_for("CNC_layout", [200, 40, 40])
        for crv in cut_curves + holes:
            attr = Rhino.DocObjects.ObjectAttributes()
            attr.LayerIndex = cnc
            rdoc.Objects.AddCurve(crv, attr)
    rdoc.Views.Redraw()
    sc.sticky[key] = True
if not do_bake:
    sc.sticky[key] = False

info = "%s\n%d x %d x %d mm  |  %s\n%d parts shown (%d total)%s" % (
    DESIGN["name"], DESIGN["w"], DESIGN["d"], DESIGN["h"], DESIGN["material"], len(breps), len(PANELS),
    "\nBaked to Rhino layers Seshat::*  (turn Bake off, then on, to bake again)" if do_bake else "")
'''

INSTRUCTIONS = (
    "SESHAT - {name}\n"
    "1. The model previews in the Rhino viewport.\n"
    "2. Explode: pull parts apart (0 to 1).\n"
    "3. Flat CNC layout: lays every part flat beside the model with drill holes.\n"
    "4. Bake to Rhino: adds the solids to Rhino on layers Seshat::<part type>.\n"
    "5. section input: type a section name (e.g. carcass, bay1, ribs) to show only that.\n"
    "Units: millimetres. Script: double-click the Python component to edit."
)


def _ascii(s: str) -> str:
    return s.encode("ascii", "replace").decode("ascii")


class _W:
    """Tiny writer for GH_IO-style XML with automatic count attributes."""

    @staticmethod
    def item(name, kind, value, index=None):
        tn, tc = TYPES[kind]
        idx = f' index="{index}"' if index is not None else ""
        head = f'<item name="{name}"{idx} type_name="{tn}" type_code="{tc}"'
        if kind == "bool":
            return f"{head}>{'true' if value else 'false'}</item>"
        if kind in ("point", "pointf"):
            return f"{head}><X>{value[0]}</X><Y>{value[1]}</Y></item>"
        if kind == "size":
            return f"{head}><W>{value[0]}</W><H>{value[1]}</H></item>"
        if kind == "rectf":
            return f"{head}><X>{value[0]}</X><Y>{value[1]}</Y><W>{value[2]}</W><H>{value[3]}</H></item>"
        if kind == "color":
            return f"{head}><ARGB>{';'.join(str(v) for v in value)}</ARGB></item>"
        if kind == "version":
            return f"{head}><Major>{value[0]}</Major><Minor>{value[1]}</Minor><Revision>{value[2]}</Revision></item>"
        if kind == "string" and value == "":
            return f"{head} />"
        return f"{head}>{escape(str(value))}</item>"

    @staticmethod
    def chunk(name, items=(), chunks=(), index=None):
        idx = f' index="{index}"' if index is not None else ""
        out = f'<chunk name="{name}"{idx}>'
        if items:
            out += f'<items count="{len(items)}">{"".join(items)}</items>'
        if chunks:
            out += f'<chunks count="{len(chunks)}">{"".join(chunks)}</chunks>'
        return out + "</chunk>"


def _g() -> str:
    return str(uuid.uuid4())


def _attrs(x, y, w, h, pivot=True):
    items = [_W.item("Bounds", "rectf", (x, y, w, h))]
    if pivot:
        items.append(_W.item("Pivot", "pointf", (x, y)))
    return _W.chunk("Attributes", items)


def _toggle(index, inst, nick, value, x, y):
    c = _W.chunk("Container", [
        _W.item("Description", "string", "Boolean (true/false) toggle"), _W.item("InstanceGuid", "guid", inst),
        _W.item("Name", "string", "Boolean Toggle"), _W.item("NickName", "string", nick),
        _W.item("Optional", "bool", False), _W.item("SourceCount", "int", 0), _W.item("ToggleValue", "bool", value),
    ], [_W.chunk("Attributes", [_W.item("Bounds", "rectf", (x, y, 150, 22))])])
    return _W.chunk("Object", [_W.item("GUID", "guid", TOGGLE), _W.item("Name", "string", "Boolean Toggle")], [c], index)


def _slider(index, inst, nick, lo, hi, val, digits, x, y):
    c = _W.chunk("Container", [
        _W.item("Description", "string", "Numeric slider for single values"), _W.item("InstanceGuid", "guid", inst),
        _W.item("Name", "string", "Number Slider"), _W.item("NickName", "string", nick),
        _W.item("Optional", "bool", False), _W.item("SourceCount", "int", 0),
    ], [_attrs(x, y, 200, 20), _W.chunk("Slider", [
        _W.item("Digits", "int", digits), _W.item("GripDisplay", "int", 1), _W.item("Interval", "int", 0),
        _W.item("Max", "double", hi), _W.item("Min", "double", lo), _W.item("SnapCount", "int", 0),
        _W.item("Value", "double", val)])])
    return _W.chunk("Object", [_W.item("GUID", "guid", SLIDER), _W.item("Name", "string", "Number Slider")], [c], index)


def _panel(index, inst, text, x, y, w, h, source=None, colour=(255, 255, 250, 90)):
    items = [_W.item("Description", "string", "A panel for custom notes and text values"), _W.item("InstanceGuid", "guid", inst),
             _W.item("Name", "string", "Panel"), _W.item("NickName", "string", ""), _W.item("Optional", "bool", False),
             _W.item("ScrollRatio", "double", 0)]
    if source:
        items += [_W.item("Source", "guid", source, 0), _W.item("SourceCount", "int", 1)]
    else:
        items.append(_W.item("SourceCount", "int", 0))
    items.append(_W.item("UserText", "string", text))
    attrs = _W.chunk("Attributes", [
        _W.item("Bounds", "rectf", (x, y, w, h)), _W.item("MarginLeft", "int", 0), _W.item("MarginRight", "int", 0),
        _W.item("MarginTop", "int", 0), _W.item("Pivot", "pointf", (x, y))])
    props = _W.chunk("PanelProperties", [
        _W.item("Colour", "color", colour), _W.item("DrawIndices", "bool", source is not None),
        _W.item("DrawPaths", "bool", source is not None), _W.item("Multiline", "bool", True),
        _W.item("SpecialCodes", "bool", False), _W.item("Stream", "bool", False), _W.item("Wrap", "bool", True),
    ], [_W.chunk("Font", [_W.item("Family", "string", "Courier New"), _W.item("Size", "single", 8)])])
    c = _W.chunk("Container", items, [attrs, props])
    return _W.chunk("Object", [_W.item("GUID", "guid", PANEL), _W.item("Name", "string", "Panel")], [c], index)


def _python(index, inst, code, inputs, outputs, x, y):
    """inputs: [(name, description, hint, source_guid|None)], outputs: [(name, description, instance_guid)]"""
    h = max(len(inputs), len(outputs)) * 20 + 4
    in_chunks, out_chunks = [], []
    for i, (nm, desc, hint, src) in enumerate(inputs):
        items = [_W.item("AllowTreeAccess", "bool", True), _W.item("Description", "string", desc),
                 _W.item("InstanceGuid", "guid", _g()), _W.item("Name", "string", nm), _W.item("NickName", "string", nm),
                 _W.item("Optional", "bool", True), _W.item("ScriptParamAccess", "int", 0), _W.item("ShowTypeHints", "bool", True)]
        if src:
            items += [_W.item("Source", "guid", src, 0), _W.item("SourceCount", "int", 1)]
        else:
            items.append(_W.item("SourceCount", "int", 0))
        items.append(_W.item("TypeHintID", "guid", hint))
        in_chunks.append(_W.chunk("InputParam", items, [_attrs(x + 2, y + 2 + 20 * i, 60, 20)], i))
    for i, (nm, desc, oguid) in enumerate(outputs):
        items = [_W.item("Description", "string", desc), _W.item("InstanceGuid", "guid", oguid), _W.item("Name", "string", nm),
                 _W.item("NickName", "string", nm), _W.item("Optional", "bool", False), _W.item("SourceCount", "int", 0)]
        out_chunks.append(_W.chunk("OutputParam", items, [_attrs(x + 112, y + 2 + 20 * i, 70, 20)], i))
    pdata = [_W.item("InputCount", "int", len(inputs))] + [_W.item("InputId", "guid", PY_IN, i) for i in range(len(inputs))]
    pdata += [_W.item("OutputCount", "int", len(outputs))] + [_W.item("OutputId", "guid", PY_OUT, i) for i in range(len(outputs))]
    c = _W.chunk("Container", [
        _W.item("CodeInput", "string", code), _W.item("Description", "string", "GhPython provides a Python script component"),
        _W.item("EditorLocation", "point", (200, 200)), _W.item("EditorSize", "size", (700, 700)),
        _W.item("HideInput", "bool", True), _W.item("HideOutput", "bool", True), _W.item("InputIsPath", "bool", False),
        _W.item("InstanceGuid", "guid", inst), _W.item("IsAdvancedMode", "bool", False), _W.item("MarshalOutGuids", "bool", True),
        _W.item("Name", "string", "GhPython Script"), _W.item("NickName", "string", "Seshat"),
    ], [_attrs(x, y, 184, h), _W.chunk("ParameterData", pdata, in_chunks + out_chunks)])
    return _W.chunk("Object", [_W.item("GUID", "guid", GHPYTHON), _W.item("Lib", "guid", "00000000-0000-0000-0000-000000000000"),
                               _W.item("Name", "string", "GhPython Script")], [c], index)


def ghx_definition(spec: FurnitureSpec, panels: List[Panel], design_id: str = "design", filename: str = "seshat.ghx") -> str:
    def rgb(hexcol):
        return [int(hexcol[i:i + 2], 16) for i in (1, 3, 5)]

    data = []
    for p in panels:
        o = {"n": _ascii(p.name), "r": p.role, "s": p.section, "b": [p.x, p.y, p.z, p.sx, p.sy, p.sz], "a": p.axis,
             "h": [[h.x, h.y, h.diameter] for h in p.holes]}
        if p.outline:
            o["o"] = [[round(u, 2), round(v, 2)] for u, v in p.outline]
        data.append(o)
    colors = {}
    for p in panels:
        colors.setdefault(p.role, rgb(p.color))
    design = {"id": _ascii(design_id), "name": _ascii(spec.name), "w": int(spec.width), "d": int(spec.depth), "h": int(spec.height),
              "material": _ascii(spec.material)}
    code = (GH_SCRIPT.replace("__NAME__", _ascii(spec.name)).replace("__DESIGN__", json.dumps(design))
            .replace("__PANELS__", json.dumps(data, separators=(",", ":"))).replace("__COLORS__", json.dumps(colors)))

    g_ex, g_lay, g_bake, g_py, g_info_out, g_sum, g_help = (_g() for _ in range(7))
    outs = [("breps", "Solids of every part (preview + bake)", _g()), ("names", "Part names", _g()),
            ("cut_curves", "Flat CNC cut outlines (when layout is on)", _g()), ("holes", "Drill holes (when layout is on)", _g()),
            ("info", "Summary", g_info_out)]
    ins = [("explode", "Explode factor 0..1", HINT_NONE, g_ex), ("layout", "Show flat CNC layout", HINT_BOOL, g_lay),
           ("bake", "Bake solids into Rhino on layers", HINT_BOOL, g_bake), ("section", "Optional section filter", HINT_STR, None)]
    objects = [
        _panel(0, g_help, INSTRUCTIONS.format(name=_ascii(spec.name)), 40, -170, 420, 150, colour=(255, 251, 230, 214)),
        _slider(1, g_ex, "Explode", 0, 1, 0, 2, 40, 60),
        _toggle(2, g_lay, "Flat CNC layout", False, 40, 100),
        _toggle(3, g_bake, "Bake to Rhino", False, 40, 140),
        _python(4, g_py, code, ins, outs, 300, 60),
        _panel(5, g_sum, "", 540, 60, 300, 90, source=g_info_out),
    ]
    now = datetime.now(timezone.utc)
    ticks = int((now - datetime(1, 1, 1, tzinfo=timezone.utc)).total_seconds() * 10_000_000)
    definition = _W.chunk("Definition", [_W.item("plugin_version", "version", (1, 0, 7))], [
        _W.chunk("DocumentHeader", [
            _W.item("DocumentID", "guid", _g()), _W.item("Preview", "string", "Shaded"), _W.item("PreviewMeshType", "int", 1),
            _W.item("PreviewNormal", "color", (100, 150, 0, 0)), _W.item("PreviewSelected", "color", (100, 0, 150, 0))]),
        _W.chunk("DefinitionProperties", [
            _W.item("Date", "date", ticks), _W.item("Description", "string", _ascii(f"Seshat design: {spec.name}")),
            _W.item("Name", "string", filename)], [
            _W.chunk("Revisions", [_W.item("RevisionCount", "int", 0)]),
            _W.chunk("Projection", [_W.item("Target", "point", (-20, 200)), _W.item("Zoom", "single", 1)]),
            _W.chunk("Views", [_W.item("ViewCount", "int", 0)])]),
        _W.chunk("RcpLayout", [_W.item("GroupCount", "int", 0)]),
        _W.chunk("GHALibraries", [_W.item("Count", "int", 1)], [_W.chunk("Library", [
            _W.item("AssemblyFullName", "string", "GhPython, Version=7.7.21160.5001, Culture=neutral, PublicKeyToken=null"),
            _W.item("AssemblyVersion", "string", "7.7.21160.5001"), _W.item("Author", "string", ""),
            _W.item("Id", "guid", "00000000-0000-0000-0000-000000000000"), _W.item("Name", "string", ""),
            _W.item("Version", "string", "")], index=0)]),
        _W.chunk("DefinitionObjects", [_W.item("ObjectCount", "int", len(objects))], objects),
    ])
    root_items = f'<items count="1">{_W.item("ArchiveVersion", "version", (0, 2, 2))}</items>'
    return ('<?xml version="1.0" encoding="utf-8" standalone="yes"?>\n<Archive name="Root">\n'
            "  <!--Grasshopper archive-->\n"
            "  <!--Grasshopper and GH_IO.dll are copyrighted by Robert McNeel & Associates-->\n"
            "  <!--Archive generated by GH_IO.dll file utility library {0.2.0002}-->\n"
            f'  {root_items}<chunks count="1">{definition}</chunks>\n</Archive>\n')
