"""Parametric furniture specification.

The AI layer (photo + prompt) produces a FurnitureSpec. Everything downstream
(3D geometry, Rhino / SketchUp / 3ds Max exports, CNC plans) is generated
deterministically from it, so a design can always be re-generated or tweaked.
All dimensions are millimetres.
"""
from __future__ import annotations

from enum import Enum
from typing import List, Literal

from pydantic import BaseModel, Field


class FurnitureType(str, Enum):
    cabinet = "cabinet"
    sideboard = "sideboard"
    tv_unit = "tv_unit"
    nightstand = "nightstand"
    bookshelf = "bookshelf"
    wardrobe = "wardrobe"
    table = "table"
    coffee_table = "coffee_table"
    desk = "desk"
    bench = "bench"
    bed = "bed"
    chair = "chair"


CASE_TYPES = {
    FurnitureType.cabinet,
    FurnitureType.sideboard,
    FurnitureType.tv_unit,
    FurnitureType.nightstand,
    FurnitureType.bookshelf,
    FurnitureType.wardrobe,
}


class Column(BaseModel):
    """One vertical bay of a case piece."""

    front: Literal["open", "doors", "drawers"] = Field(
        description="What closes this bay: open shelving, hinged door(s) or a drawer stack."
    )
    shelves: int = Field(ge=0, le=12, description="Number of internal shelves (ignored for drawers).")
    drawers: int = Field(ge=0, le=8, description="Number of drawers when front == 'drawers'.")
    width_ratio: float = Field(gt=0, le=10, description="Relative width of this bay versus the other bays.")


class FurnitureSpec(BaseModel):
    name: str = Field(description="Short product-style name, e.g. 'Oslo Oak Sideboard'.")
    furniture_type: FurnitureType
    style: str = Field(description="Style keywords, e.g. 'mid-century, rounded edges, slatted doors'.")
    description: str = Field(description="One or two sentences describing the design intent.")
    width: float = Field(ge=200, le=4000, description="Overall width (X) in mm.")
    depth: float = Field(ge=150, le=2500, description="Overall depth (Y) in mm.")
    height: float = Field(ge=150, le=2800, description="Overall height (Z) in mm.")
    material: str = Field(description="Sheet material, e.g. 'Birch plywood', 'Oak veneered MDF'.")
    thickness: float = Field(ge=9, le=40, description="Main sheet thickness in mm (typically 18).")
    back_thickness: float = Field(ge=3, le=18, description="Back panel thickness in mm (typically 6).")
    base: Literal["none", "plinth", "legs", "slab"] = Field(
        description="Base style: none, recessed plinth, panel legs, or full slab sides to the floor."
    )
    base_height: float = Field(ge=0, le=600, description="Height of plinth/legs in mm (0 if none).")
    top_overhang: float = Field(ge=0, le=300, description="Top overhang beyond the carcass in mm.")
    columns: List[Column] = Field(
        description="Vertical bays for case furniture (cabinets, shelves, wardrobes). Use one bay for tables/beds/chairs."
    )
    color: str = Field(description="Dominant finish colour as a hex string, e.g. '#c8a27a'.")


DEFAULT_SPECS = {
    FurnitureType.cabinet: dict(width=900, depth=450, height=900, base="plinth", base_height=80,
                                columns=[dict(front="doors", shelves=1, drawers=0, width_ratio=1)]),
    FurnitureType.sideboard: dict(width=1800, depth=450, height=780, base="legs", base_height=180,
                                  columns=[dict(front="doors", shelves=1, drawers=0, width_ratio=1),
                                           dict(front="drawers", shelves=0, drawers=3, width_ratio=1),
                                           dict(front="doors", shelves=1, drawers=0, width_ratio=1)]),
    FurnitureType.tv_unit: dict(width=1800, depth=400, height=500, base="legs", base_height=120,
                                columns=[dict(front="drawers", shelves=0, drawers=2, width_ratio=1),
                                         dict(front="open", shelves=1, drawers=0, width_ratio=1.2),
                                         dict(front="drawers", shelves=0, drawers=2, width_ratio=1)]),
    FurnitureType.nightstand: dict(width=500, depth=400, height=550, base="legs", base_height=150,
                                   columns=[dict(front="drawers", shelves=0, drawers=2, width_ratio=1)]),
    FurnitureType.bookshelf: dict(width=1000, depth=320, height=1900, base="plinth", base_height=60,
                                  columns=[dict(front="open", shelves=4, drawers=0, width_ratio=1),
                                           dict(front="open", shelves=4, drawers=0, width_ratio=1)]),
    FurnitureType.wardrobe: dict(width=1600, depth=600, height=2200, base="plinth", base_height=80,
                                 columns=[dict(front="doors", shelves=1, drawers=0, width_ratio=1),
                                          dict(front="doors", shelves=5, drawers=0, width_ratio=1)]),
    FurnitureType.table: dict(width=1800, depth=900, height=750, base="legs", base_height=0, top_overhang=60,
                              columns=[dict(front="open", shelves=0, drawers=0, width_ratio=1)]),
    FurnitureType.coffee_table: dict(width=1100, depth=600, height=400, base="slab", base_height=0, top_overhang=0,
                                     columns=[dict(front="open", shelves=1, drawers=0, width_ratio=1)]),
    FurnitureType.desk: dict(width=1400, depth=700, height=750, base="slab", base_height=0, top_overhang=30,
                             columns=[dict(front="open", shelves=0, drawers=0, width_ratio=1)]),
    FurnitureType.bench: dict(width=1200, depth=380, height=450, base="slab", base_height=0, top_overhang=20,
                              columns=[dict(front="open", shelves=0, drawers=0, width_ratio=1)]),
    FurnitureType.bed: dict(width=1600, depth=2100, height=1000, base="legs", base_height=300, top_overhang=0,
                            columns=[dict(front="open", shelves=0, drawers=0, width_ratio=1)]),
    FurnitureType.chair: dict(width=460, depth=520, height=800, base="slab", base_height=450, top_overhang=0,
                              columns=[dict(front="open", shelves=0, drawers=0, width_ratio=1)]),
}


def default_spec(ftype: FurnitureType, **overrides) -> FurnitureSpec:
    base = dict(
        name=f"Custom {ftype.value.replace('_', ' ').title()}",
        furniture_type=ftype,
        style="modern minimal",
        description=f"A CNC-ready {ftype.value.replace('_', ' ')} made from sheet material.",
        material="Birch plywood",
        thickness=18,
        back_thickness=6,
        top_overhang=0,
        color="#c8a27a",
    )
    base.update(DEFAULT_SPECS[ftype])
    base.update({k: v for k, v in overrides.items() if v is not None})
    return FurnitureSpec(**base)
