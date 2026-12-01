"""Seed the public library with ready-to-remix parametric templates."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from .db import Design
from .pipeline import build
from .spec import Column, FurnitureType, default_spec

TEMPLATES = [
    (FurnitureType.lounge_chair, dict(name="Wave Lounge Chair", style="sculptural, parametric ribs, organic",
                                      color="#dcc39a", material="Birch plywood", band_width=90, rib_gap=24),
     "Sculptural armless lounge chair of parallel plywood ribs forming a continuous S-curve wave"),
    (FurnitureType.bench, dict(name="Arc Ribbed Bench", style="parametric, slatted arch", color="#d6b88a",
                               construction="ribbed", band_width=70, rib_gap=30, width=1300, depth=400, height=450),
     "Slatted bench of arched plywood ribs joined by threaded rods"),
    (FurnitureType.sideboard, dict(name="Oslo Sideboard", style="scandinavian, slim legs", color="#c8a27a",
                                   material="Oak veneered plywood"),
     "Scandinavian oak sideboard, doors either side and a 3-drawer centre stack on slim legs"),
    (FurnitureType.tv_unit, dict(name="Kyoto Media Console", style="japandi, low", color="#6b4a2f",
                                 material="Walnut veneered plywood"),
     "Low walnut media console, open centre bay with drawers left and right"),
    (FurnitureType.bookshelf, dict(name="Atlas Bookcase", style="modern minimal", color="#e3cfa8",
                                   columns=[Column(front="open", shelves=4, drawers=0, width_ratio=1)] * 3,
                                   width=1500),
     "Three-bay birch plywood bookcase with four shelves per bay"),
    (FurnitureType.wardrobe, dict(name="Nord Wardrobe", style="classic, flush doors", color="#f2efe9",
                                  material="White MDF"),
     "Two-bay flush door wardrobe with hanging space and shelving"),
    (FurnitureType.nightstand, dict(name="Lune Nightstand", style="mid-century", color="#9b4a2e",
                                    material="Cherry veneered plywood"),
     "Mid-century bedside table with two drawers on tapered legs"),
    (FurnitureType.cabinet, dict(name="Forge Utility Cabinet", style="industrial", color="#9a9a96",
                                 material="Grey birch plywood",
                                 columns=[Column(front="doors", shelves=2, drawers=0, width_ratio=1),
                                          Column(front="drawers", shelves=0, drawers=4, width_ratio=0.8)]),
     "Workshop cabinet with door bay and four-drawer stack"),
    (FurnitureType.table, dict(name="Harvest Dining Table", style="rustic modern", color="#c8a27a",
                               material="Oak veneered plywood"), "Six-seat dining table with apron and panel legs"),
    (FurnitureType.coffee_table, dict(name="Slab Coffee Table", style="brutalist minimal", color="#e3cfa8"),
     "Slab-leg coffee table with a lower shelf"),
    (FurnitureType.desk, dict(name="Studio Desk", style="modern minimal", color="#f2efe9", material="White laminated plywood"),
     "Home office desk with slab legs, modesty panel and a shallow drawer shelf"),
    (FurnitureType.bench, dict(name="Hallway Bench", style="japandi", color="#d9c7a5", material="Ash plywood"),
     "Laminated-seat hallway bench"),
    (FurnitureType.bed, dict(name="Haven Queen Bed", style="scandinavian", color="#e3cfa8"),
     "Queen bed frame with tall headboard and plywood slats"),
    (FurnitureType.chair, dict(name="Flatpack Chair", style="flat-pack modern", color="#c8a27a"),
     "CNC flat-pack plywood dining chair"),
]


def seed_library(db: Session) -> None:
    existing = set(db.scalars(select(Design.name).where(Design.is_template.is_(True))).all())
    for ftype, overrides, prompt in TEMPLATES:
        if overrides["name"] in existing:
            continue
        spec = default_spec(ftype, **overrides)
        d = Design(user_id=None, name=spec.name, category=ftype.value, prompt=prompt, engine="template",
                   spec=spec.model_dump(mode="json"), panels=[], formats=["rhino", "sketchup", "3dsmax"],
                   is_template=True, is_public=True)
        db.add(d)
        db.commit()
        r = build(spec, d.id, d.formats)
        d.panels, d.stats, d.thumbnail_svg = r["panels"], r["stats"], r["thumbnail"]
        db.commit()
