"""Photo reference + prompt  ->  FurnitureSpec.

Uses Claude (vision + structured outputs) when ANTHROPIC_API_KEY (or another
Anthropic credential) is configured; otherwise falls back to a deterministic
prompt parser so the platform still works offline / in development.
"""
from __future__ import annotations

import base64
import logging
import os
import re
from typing import Optional

from typing import List, Literal, Optional

from pydantic import Field

from .spec import FurnitureSpec, FurnitureType, ProfilePoint, RefBox, default_spec


class AISpec(FurnitureSpec):
    """Same as FurnitureSpec, but the model must decide every construction field explicitly."""

    construction: Literal["panel", "ribbed"] = Field(
        description=FurnitureSpec.model_fields["construction"].description)
    profile: List[ProfilePoint] = Field(description=FurnitureSpec.model_fields["profile"].description)
    band_width: float = Field(description=FurnitureSpec.model_fields["band_width"].description)
    rib_gap: float = Field(description=FurnitureSpec.model_fields["rib_gap"].description)
    ref_box: Optional[RefBox] = Field(description=FurnitureSpec.model_fields["ref_box"].description)
    ref_flip: bool = Field(description=FurnitureSpec.model_fields["ref_flip"].description)

log = logging.getLogger("seshat.ai")

MODEL = os.getenv("SESHAT_MODEL", "claude-opus-5-5")

SYSTEM_PROMPT = """You are a senior furniture designer and CNC production engineer.
You turn a client's reference photo and brief into a parametric specification for
furniture built entirely from flat sheet material (plywood / MDF / veneered board)
that will be cut on a 3-axis CNC router.

Rules:
- All dimensions are millimetres. Use realistic ergonomic sizes (table height ~740-760,
  seat height ~430-460, counter/sideboard ~750-900, kitchen depth ~560-600).
- If the brief states dimensions, use them exactly. Otherwise estimate from the photo's
  proportions and typical sizes for that furniture type.
- Choose the closest furniture_type. Describe the bays left to right in `columns`
  (open shelving, doors or drawer stacks) with relative width_ratio values.
  Tables, desks, benches, beds and chairs use exactly one column.
- thickness is usually 18 (or 25 for heavy tops); back_thickness usually 6.
- color is the dominant finish seen in the photo (or requested), as #rrggbb.
- name should read like a product name.

Construction - choose the one that can actually reproduce the reference:
- construction="panel": boxy pieces made of flat rectangular boards (cabinets, shelving, beds,
  most tables and desks). Set profile to [] for panel pieces.
- construction="ribbed": anything sculptural, curved, wavy, slatted, "parametric", bentwood-looking or
  organic - e.g. a wave lounge chair, a curved bench, a slatted stool. The piece is built from many
  identical plywood ribs, each cut to the same curved side silhouette, stacked across the width with
  air gaps and joined by threaded rods. For ribbed pieces you MUST trace the side silhouette:
  * look at the piece from the side (front of the piece on the left, y=0; back on the right, y=1;
    floor z=0; top z=1) and give 8-20 `profile` points along the CENTRE LINE of the curved band, in
    order from one end of the band to the other (e.g. back floor runner -> front curl -> seat dip ->
    backrest -> top curl). Points must follow the curve smoothly; never zig-zag back on themselves.
  * band_width = the depth of the curved band of each rib in mm (a 3.5 inch slat = ~90 mm).
  * rib_gap = the air gap between ribs in mm (estimate from the photo; 15-40 typical).
  * thickness = rib sheet thickness (usually 18). width = total width across all ribs.
  * use furniture_type "lounge_chair" for reclined/lounge seating.

Reference alignment (the client checks your result by overlaying it on their photo):
- ref_box = the tight bounding box of the furniture piece in the photo, as fractions of the image
  (x, y = top-left corner; w, h = size). Null when there is no photo.
- ref_flip = true when the piece's front faces the right-hand side of the photo.
- For ribbed pieces, trace `profile` in that same box so the curve lands on the photo's silhouette:
  y measured from the FRONT edge of the box toward the back, z from the BOTTOM of the box upward.
- If the photo is a side view, make depth/height follow the box proportions."""


def _has_credentials() -> bool:
    return bool(os.getenv("ANTHROPIC_API_KEY") or os.getenv("ANTHROPIC_AUTH_TOKEN"))


def generate_spec(prompt: str, image_bytes: Optional[bytes] = None, image_mime: Optional[str] = None,
                  hints: Optional[dict] = None) -> tuple[FurnitureSpec, str]:
    """Return (spec, engine) where engine is 'claude' or 'heuristic'."""
    hints = {k: v for k, v in (hints or {}).items() if v not in (None, "", 0)}
    if _has_credentials():
        try:
            return _claude_spec(prompt, image_bytes, image_mime, hints), "claude"
        except Exception as exc:  # network, refusal, validation...
            log.warning("Claude spec generation failed, using heuristic: %s", exc)
    return heuristic_spec(prompt, hints), "heuristic"


def _claude_spec(prompt, image_bytes, image_mime, hints) -> FurnitureSpec:
    import anthropic

    client = anthropic.Anthropic()
    content = []
    if image_bytes:
        content.append({"type": "image", "source": {
            "type": "base64", "media_type": image_mime or "image/jpeg",
            "data": base64.standard_b64encode(image_bytes).decode("utf-8")}})
    brief = f"Client brief:\n{prompt or '(no text brief - design from the photo)'}"
    if hints:
        brief += "\n\nHard constraints from the order form (must be respected):\n" + \
                 "\n".join(f"- {k}: {v}" for k, v in hints.items())
    content.append({"type": "text", "text": brief})

    response = client.beta.messages.parse(
        model=MODEL,
        max_tokens=16000,
        system=SYSTEM_PROMPT,
        thinking={"type": "adaptive"},
        output_config={"effort": "medium"},
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        messages=[{"role": "user", "content": content}],
        output_format=AISpec,
    )
    if response.stop_reason == "refusal":
        raise RuntimeError("model declined the request")
    parsed = response.parsed_output
    if parsed is None:
        raise RuntimeError(f"no structured output (stop_reason={response.stop_reason})")
    data = parsed.model_dump()
    data["band_width"] = min(max(data["band_width"], 30), 300)
    data["rib_gap"] = min(max(data["rib_gap"], 3), 300)
    data["profile"] = [{"y": min(max(p["y"], 0), 1), "z": min(max(p["z"], 0), 1)} for p in data["profile"]][:24]
    return _apply_hints(FurnitureSpec(**data), hints)


def _apply_hints(spec: FurnitureSpec, hints: dict) -> FurnitureSpec:
    data = spec.model_dump()
    for k in ("width", "depth", "height", "thickness", "material"):
        if k in hints:
            data[k] = hints[k]
    if "furniture_type" in hints:
        data["furniture_type"] = hints["furniture_type"]
    return FurnitureSpec(**data)


# ------------------------------------------------------------------ fallback
KEYWORDS = [
    (FurnitureType.tv_unit, ["tv", "media", "console unit"]),
    (FurnitureType.nightstand, ["nightstand", "bedside", "night stand"]),
    (FurnitureType.sideboard, ["sideboard", "credenza", "buffet", "dresser"]),
    (FurnitureType.bookshelf, ["bookshelf", "bookcase", "shelving", "shelf"]),
    (FurnitureType.wardrobe, ["wardrobe", "closet", "armoire"]),
    (FurnitureType.coffee_table, ["coffee table", "side table", "low table"]),
    (FurnitureType.desk, ["desk", "workstation"]),
    (FurnitureType.table, ["dining", "table"]),
    (FurnitureType.bench, ["bench"]),
    (FurnitureType.bed, ["bed"]),
    (FurnitureType.lounge_chair, ["lounge", "recliner", "chaise", "armchair", "easy chair"]),
    (FurnitureType.chair, ["chair", "stool"]),
    (FurnitureType.cabinet, ["cabinet", "cupboard", "storage"]),
]
COLORS = {"oak": "#c8a27a", "walnut": "#6b4a2f", "white": "#f2efe9", "black": "#2b2b2b", "birch": "#e3cfa8",
          "ash": "#d9c7a5", "green": "#5d7a5b", "blue": "#4a6a8a", "grey": "#9a9a96", "gray": "#9a9a96",
          "pine": "#e0c08f", "cherry": "#9b4a2e", "maple": "#e6cfa3", "light": "#dcc39a", "natural": "#d6b88a"}


def heuristic_spec(prompt: str, hints: Optional[dict] = None) -> FurnitureSpec:
    hints = hints or {}
    text = (prompt or "").lower()
    ftype = FurnitureType(hints["furniture_type"]) if "furniture_type" in hints else next(
        (ft for ft, words in KEYWORDS if any(w in text for w in words)), FurnitureType.cabinet)
    overrides: dict = {}
    m = re.search(r"(\d{3,4})\s*[x×*]\s*(\d{2,4})\s*[x×*]\s*(\d{2,4})", text)
    if m:
        overrides.update(width=float(m.group(1)), depth=float(m.group(2)), height=float(m.group(3)))
    for key, pat in (("width", r"(\d{3,4})\s*(?:mm)?\s*(?:wide|width)"), ("height", r"(\d{3,4})\s*(?:mm)?\s*(?:tall|high|height)"),
                     ("depth", r"(\d{2,4})\s*(?:mm)?\s*(?:deep|depth)")):
        mm = re.search(pat, text)
        if mm:
            overrides[key] = float(mm.group(1))
    for word, col in COLORS.items():
        if word in text:
            overrides["color"] = col
            overrides["material"] = f"{word.title()} veneered plywood" if word in ("oak", "walnut", "ash", "cherry") else "Birch plywood"
            break
    ribbed_words = ("slat", "rib", "wave", "s-curve", "curve", "curved", "sculptural", "fluid", "bentwood",
                    "organic", "parametric", "flowing", "undulat")
    if any(w in text for w in ribbed_words) and ftype.value in ("chair", "lounge_chair", "bench", "coffee_table",
                                                                 "table", "bookshelf"):
        overrides["construction"] = "ribbed"
        mm = re.search(r"(\d+(?:\.\d+)?)\s*(?:-|\s)?(inch|in\b|\"|mm|cm)\s*(?:-|\s)?wide", text)
        if mm:
            val, unit = float(mm.group(1)), mm.group(2)
            overrides["band_width"] = round(max(30.0, min(300.0, val * (25.4 if unit in ("inch", "in", '"') else
                                                                   10 if unit == "cm" else 1))))
    spec = default_spec(ftype, **overrides)
    data = spec.model_dump()
    nd = re.search(r"(\d)\s*drawers?", text)
    ns = re.search(r"(\d)\s*shel", text)
    nb = re.search(r"(\d)\s*(?:bays|columns|sections)", text)
    if ftype.value in ("cabinet", "sideboard", "tv_unit", "nightstand", "bookshelf", "wardrobe"):
        cols = data["columns"]
        if nb:
            n = max(1, min(6, int(nb.group(1))))
            cols = [dict(cols[i % len(cols)]) for i in range(n)]
        if nd:
            cols[0 if len(cols) == 1 else len(cols) // 2].update(front="drawers", drawers=int(nd.group(1)), shelves=0)
        if ns:
            for c in cols:
                if c["front"] != "drawers":
                    c["shelves"] = int(ns.group(1))
        if "open" in text:
            for c in cols:
                if c["front"] == "doors":
                    c["front"] = "open"
        data["columns"] = cols
    if "leg" in text:
        data["base"], data["base_height"] = "legs", max(data["base_height"], 150)
    if "plinth" in text:
        data["base"], data["base_height"] = "plinth", 80
    words = [w for w in re.findall(r"[a-z\-]+", text) if w in ("modern", "minimal", "scandinavian", "japandi",
                                                              "industrial", "mid-century", "rustic", "classic",
                                                              "sculptural", "organic", "parametric")]
    if words:
        data["style"] = ", ".join(dict.fromkeys(words))
        data["name"] = f"{words[0].title()} {ftype.value.replace('_', ' ').title()}"
    data["description"] = (prompt or data["description"])[:280]
    return _apply_hints(FurnitureSpec(**data), hints)
