from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from . import billing
from .ai import generate_spec
from .auth import create_token, current_user, hash_password, optional_user, verify_password
from .db import Design, SessionLocal, User, get_db, init_db
from .pipeline import build, design_dir, sheet_previews, zip_bundle
from .spec import FurnitureSpec, FurnitureType, ProfilePoint, RefBox

app = FastAPI(title="Seshat", version="1.0.0")
app.add_middleware(CORSMiddleware, allow_origins=os.getenv("CORS_ORIGINS", "http://localhost:5173").split(","),
                   allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

MAX_IMAGE = 8 * 1024 * 1024
# Render sets RENDER_GIT_COMMIT; elsewhere fall back to the build arg / env, then "dev"
APP_VERSION = (os.getenv("RENDER_GIT_COMMIT") or os.getenv("SESHAT_VERSION") or "dev")[:7]
ALLOWED_MIME = {"image/jpeg", "image/png", "image/webp", "image/gif"}


@app.on_event("startup")
def _startup():
    init_db()
    from .seed import seed_library
    with SessionLocal() as db:
        seed_library(db)


# ------------------------------------------------------------------ schemas
class RegisterIn(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)
    name: str = ""


class LoginIn(BaseModel):
    email: EmailStr
    password: str


class CheckoutIn(BaseModel):
    plan: str


def user_out(db: Session, u: User) -> dict:
    p = billing.plan_of(u)
    return {"id": u.id, "email": u.email, "name": u.name, "plan": p["id"], "plan_name": p["name"],
            "subscription_status": u.subscription_status,
            "current_period_end": u.current_period_end.isoformat() if u.current_period_end else None,
            "usage": billing.usage(db, u), "entitlements": {k: p[k] for k in ("formats", "cnc_dxf", "nesting")}}


def design_out(d: Design, full: bool = False, viewer: Optional[User] = None) -> dict:
    out = {"id": d.id, "name": d.name, "category": d.category, "prompt": d.prompt, "engine": d.engine,
           "stats": d.stats, "formats": d.formats, "thumbnail_svg": d.thumbnail_svg, "is_template": d.is_template,
           "is_public": d.is_public, "created_at": d.created_at.isoformat(),
           "dimensions": {k: d.spec.get(k) for k in ("width", "depth", "height")},
           "style": d.spec.get("style"), "material": d.spec.get("material"),
           "has_reference": bool(d.reference_image),
           "is_owner": bool(viewer and d.user_id == viewer.id)}
    if full:
        out.update(spec=d.spec, panels=d.panels, sheets_svg=sheet_previews(d.panels))
    return out


# ------------------------------------------------------------------ auth
@app.post("/api/auth/register")
def register(body: RegisterIn, db: Session = Depends(get_db)):
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(409, "An account with this email already exists")
    u = User(email=body.email.lower(), name=body.name.strip(), password_hash=hash_password(body.password))
    db.add(u)
    db.commit()
    return {"token": create_token(u), "user": user_out(db, u)}


@app.post("/api/auth/login")
def login(body: LoginIn, db: Session = Depends(get_db)):
    u = db.scalar(select(User).where(User.email == body.email.lower()))
    if not u or not verify_password(body.password, u.password_hash):
        raise HTTPException(401, "Incorrect email or password")
    return {"token": create_token(u), "user": user_out(db, u)}


@app.get("/api/auth/me")
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return user_out(db, user)


# ------------------------------------------------------------------ billing
@app.get("/api/billing/plans")
def plans():
    return {"plans": list(billing.PLANS.values()), "stripe_enabled": billing.stripe_enabled()}


@app.post("/api/billing/checkout")
def checkout(body: CheckoutIn, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        return billing.start_checkout(db, user, body.plan)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.post("/api/billing/portal")
def portal(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return billing.portal_or_cancel(db, user)


@app.post("/api/billing/webhook")
async def stripe_webhook(request: Request, db: Session = Depends(get_db)):
    if not billing.stripe_enabled():
        raise HTTPException(404, "Stripe not configured")
    try:
        billing.handle_webhook(db, await request.body(), request.headers.get("stripe-signature"))
    except Exception as e:
        raise HTTPException(400, f"Webhook error: {e}")
    return {"ok": True}


# ------------------------------------------------------------------ designs
def _parse_formats(raw: str, user: User) -> list[str]:
    wanted = [f.strip() for f in (raw or "").split(",") if f.strip()]
    allowed = billing.plan_of(user)["formats"]
    bad = [f for f in wanted if f not in ("rhino", "sketchup", "3dsmax")]
    if bad:
        raise HTTPException(400, f"Unknown format(s): {', '.join(bad)}")
    locked = [f for f in wanted if f not in allowed]
    if locked:
        raise HTTPException(402, f"Your plan does not include: {', '.join(locked)}. Upgrade to unlock.")
    return wanted or allowed[:1]


def _check_quota(db: Session, user: User):
    u = billing.usage(db, user)
    if u["limit"] is not None and u["used"] >= u["limit"]:
        raise HTTPException(402, f"Monthly limit of {u['limit']} designs reached. Upgrade your plan for more.")


@app.post("/api/designs")
async def create_design(
    prompt: str = Form(""),
    formats: str = Form("sketchup"),
    furniture_type: Optional[str] = Form(None),
    width: Optional[float] = Form(None),
    depth: Optional[float] = Form(None),
    height: Optional[float] = Form(None),
    thickness: Optional[float] = Form(None),
    material: Optional[str] = Form(None),
    template_id: Optional[int] = Form(None),
    image: Optional[UploadFile] = File(None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    fmts = _parse_formats(formats, user)
    _check_quota(db, user)
    if not prompt.strip() and not image and not template_id:
        raise HTTPException(400, "Provide a reference photo, a prompt, or both.")
    if furniture_type and furniture_type not in FurnitureType.__members__:
        raise HTTPException(400, "Unknown furniture type")
    img_bytes, mime = None, None
    if image and image.filename:
        mime = image.content_type
        if mime not in ALLOWED_MIME:
            raise HTTPException(400, "Reference must be a JPEG, PNG, WEBP or GIF image")
        img_bytes = await image.read()
        if len(img_bytes) > MAX_IMAGE:
            raise HTTPException(413, "Image too large (max 8 MB)")
    hints = {"furniture_type": furniture_type, "width": width, "depth": depth, "height": height,
             "thickness": thickness, "material": material}

    if template_id:
        tpl = db.get(Design, template_id)
        if not tpl or not (tpl.is_template or tpl.is_public or tpl.user_id == user.id):
            raise HTTPException(404, "Template not found")
        base = dict(tpl.spec)
        base.update({k: v for k, v in hints.items() if v})
        spec, engine = FurnitureSpec(**base), "template"
        if prompt.strip() or img_bytes:
            hints2 = {**{k: base[k] for k in ("furniture_type", "width", "depth", "height")}, **{k: v for k, v in hints.items() if v}}
            spec, engine = generate_spec(f"Start from this existing design: {spec.model_dump_json()}\n\nChanges requested: {prompt}",
                                         img_bytes, mime, hints2)
    else:
        spec, engine = generate_spec(prompt, img_bytes, mime, hints)

    d = Design(user_id=user.id, name=spec.name, category=spec.furniture_type.value, prompt=prompt, engine=engine,
               spec=spec.model_dump(mode="json"), panels=[], formats=fmts)
    db.add(d)
    db.commit()
    result = build(spec, d.id, fmts)
    if img_bytes:
        ext = {"image/png": "png", "image/webp": "webp", "image/gif": "gif"}.get(mime, "jpg")
        ref = design_dir(d.id) / f"reference.{ext}"
        ref.write_bytes(img_bytes)
        d.reference_image = str(ref)
    d.panels, d.stats, d.thumbnail_svg = result["panels"], result["stats"], result["thumbnail"]
    db.commit()
    return design_out(d, full=True, viewer=user)


class SpecUpdate(BaseModel):
    spec: FurnitureSpec
    formats: Optional[list[str]] = None


@app.put("/api/designs/{design_id}")
def update_design(design_id: int, body: SpecUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _own(db, design_id, user)
    if billing.plan_of(user)["id"] == "free":
        raise HTTPException(402, "Parametric re-editing is available on Pro and Studio plans.")
    fmts = _parse_formats(",".join(body.formats or d.formats), user)
    result = build(body.spec, d.id, fmts)
    d.spec, d.name, d.category = body.spec.model_dump(mode="json"), body.spec.name, body.spec.furniture_type.value
    d.panels, d.stats, d.thumbnail_svg, d.formats = result["panels"], result["stats"], result["thumbnail"], fmts
    db.commit()
    return design_out(d, full=True, viewer=user)


class FitUpdate(BaseModel):
    """Result of the 'Match reference' step: the user's traced silhouette and photo alignment."""
    profile: list[ProfilePoint] = Field(min_length=3, max_length=40)
    ref_box: RefBox
    ref_flip: bool = False
    band_width: float = Field(ge=30, le=300)
    rib_gap: float = Field(ge=3, le=300)
    depth: float = Field(ge=150, le=2500)
    height: float = Field(ge=150, le=2800)
    width: Optional[float] = Field(default=None, ge=200, le=4000)


@app.put("/api/designs/{design_id}/fit")
def fit_to_reference(design_id: int, body: FitUpdate, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Available on every plan: matching the user's own reference is the core accuracy guarantee."""
    d = _own(db, design_id, user)
    data = dict(d.spec)
    data.update(construction="ribbed", profile=[p.model_dump() for p in body.profile], ref_box=body.ref_box.model_dump(),
                ref_flip=body.ref_flip, band_width=body.band_width, rib_gap=body.rib_gap,
                depth=body.depth, height=body.height)
    if body.width:
        data["width"] = body.width
    if data.get("furniture_type") not in ("chair", "lounge_chair", "bench", "coffee_table", "table", "bookshelf"):
        data["furniture_type"] = "lounge_chair"
    spec = FurnitureSpec(**data)
    result = build(spec, d.id, d.formats)
    d.spec, d.category = spec.model_dump(mode="json"), spec.furniture_type.value
    d.panels, d.stats, d.thumbnail_svg = result["panels"], result["stats"], result["thumbnail"]
    db.commit()
    return design_out(d, full=True, viewer=user)


@app.post("/api/designs/{design_id}/reference")
async def upload_reference(design_id: int, image: UploadFile = File(...), user: User = Depends(current_user),
                           db: Session = Depends(get_db)):
    d = _own(db, design_id, user)
    if image.content_type not in ALLOWED_MIME:
        raise HTTPException(400, "Reference must be a JPEG, PNG, WEBP or GIF image")
    data = await image.read()
    if len(data) > MAX_IMAGE:
        raise HTTPException(413, "Image too large (max 8 MB)")
    ext = {"image/png": "png", "image/webp": "webp", "image/gif": "gif"}.get(image.content_type, "jpg")
    folder = design_dir(d.id)
    folder.mkdir(parents=True, exist_ok=True)
    for old in folder.glob("reference.*"):
        old.unlink()
    ref = folder / f"reference.{ext}"
    ref.write_bytes(data)
    d.reference_image = str(ref)
    db.commit()
    return design_out(d, full=True, viewer=user)


@app.get("/api/designs")
def my_designs(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(Design).where(Design.user_id == user.id).order_by(Design.created_at.desc())).all()
    return [design_out(d, viewer=user) for d in rows]


@app.get("/api/designs/{design_id}")
def get_design(design_id: int, user: Optional[User] = Depends(optional_user), db: Session = Depends(get_db)):
    d = db.get(Design, design_id)
    if not d or not (d.is_template or d.is_public or (user and d.user_id == user.id)):
        raise HTTPException(404, "Design not found")
    return design_out(d, full=True, viewer=user)


@app.delete("/api/designs/{design_id}")
def delete_design(design_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _own(db, design_id, user)
    db.delete(d)
    db.commit()
    import shutil
    shutil.rmtree(design_dir(design_id), ignore_errors=True)
    return {"ok": True}


@app.post("/api/designs/{design_id}/publish")
def publish(design_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _own(db, design_id, user)
    if billing.plan_of(user)["id"] != "studio":
        raise HTTPException(402, "Publishing to the public library is a Studio feature.")
    d.is_public = not d.is_public
    db.commit()
    return design_out(d, viewer=user)


@app.get("/api/designs/{design_id}/reference")
def reference(design_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _own(db, design_id, user)
    if not d.reference_image or not Path(d.reference_image).exists():
        raise HTTPException(404, "No reference image")
    return FileResponse(d.reference_image)


BUNDLES = ("rhino", "sketchup", "3dsmax", "cnc")
FILE_LABELS = {".3dm": "Rhino model", ".ghx": "Grasshopper definition (open in Grasshopper)", ".py": "Grasshopper script (paste)", ".rb": "SketchUp builder script",
               ".dae": "SketchUp / Collada model", ".ms": "3ds Max builder script", ".obj": "OBJ mesh",
               ".mtl": "OBJ materials", ".dxf": "CNC DXF", ".svg": "Sheet preview", ".csv": "Cut list",
               ".json": "Parametric spec"}


def _allowed(plan: dict, bundle: str) -> bool:
    return plan["cnc_dxf"] if bundle == "cnc" else bundle in plan["formats"]


def _ensure_files(db: Session, d: Design, plan: dict, bundles) -> None:
    """Make sure the requested bundles exist on disk. Formats included in the plan but not ticked
    when the design was created (or wiped by a host restart) are generated on demand."""
    root = design_dir(d.id)
    wanted = [b for b in bundles if b != "cnc"]
    missing = [b for b in bundles if not (root / b).exists() or not any((root / b).rglob("*.*"))]
    if not missing:
        return
    formats = sorted(set(d.formats) | set(wanted))
    build(FurnitureSpec(**d.spec), d.id, formats)
    if formats != sorted(d.formats):
        d.formats = formats
        db.commit()


@app.get("/api/designs/{design_id}/files")
def list_files(design_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Every downloadable file of a design, grouped by bundle, with plan locks."""
    d = _own(db, design_id, user)
    plan = billing.plan_of(user)
    unlocked = [b for b in BUNDLES if _allowed(plan, b)]
    _ensure_files(db, d, plan, unlocked)
    root = design_dir(d.id)
    groups = []
    for b in BUNDLES:
        files = []
        if _allowed(plan, b) and (root / b).exists():
            for f in sorted((root / b).rglob("*")):
                if f.is_file():
                    rel = f.relative_to(root).as_posix()
                    files.append({"path": rel, "name": f.name, "size": f.stat().st_size,
                                  "label": FILE_LABELS.get(f.suffix.lower(), f.suffix.upper().lstrip(".")),
                                  "folder": f.parent.relative_to(root).as_posix()})
        groups.append({"bundle": b, "locked": not _allowed(plan, b), "files": files})
    return {"groups": groups, "spec": "spec.json" if (root / "spec.json").exists() else None}


@app.get("/api/designs/{design_id}/file/{path:path}")
def download_file(design_id: int, path: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _own(db, design_id, user)
    plan = billing.plan_of(user)
    root = design_dir(d.id).resolve()
    target = (root / path).resolve()
    if root not in target.parents:
        raise HTTPException(400, "Invalid file path")
    bundle = target.relative_to(root).parts[0]
    if target.name.startswith("reference."):
        raise HTTPException(404, "File not found")
    if bundle in BUNDLES:
        if not _allowed(plan, bundle):
            raise HTTPException(402, f"{bundle} files are not included in your plan. Upgrade to unlock.")
        _ensure_files(db, d, plan, [bundle])
    if not target.is_file():
        raise HTTPException(404, "File not found")
    return FileResponse(target, filename=target.name)


@app.get("/api/designs/{design_id}/download/{what}")
def download(design_id: int, what: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    d = _own(db, design_id, user)
    plan = billing.plan_of(user)
    if what not in BUNDLES + ("all",):
        raise HTTPException(400, "Unknown bundle")
    targets = [b for b in BUNDLES if _allowed(plan, b)] if what == "all" else [what]
    if what != "all" and not _allowed(plan, what):
        raise HTTPException(402, "CNC DXF files are available on Pro and Studio plans" if what == "cnc"
                            else f"{what} export requires an upgrade")
    _ensure_files(db, d, plan, targets)
    data = zip_bundle(d.id, targets)
    fname = re.sub(r"[^A-Za-z0-9_-]+", "_", d.name) + f"_{what}.zip"
    return Response(data, media_type="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{fname}"'})


def _own(db: Session, design_id: int, user: User) -> Design:
    d = db.get(Design, design_id)
    if not d or d.user_id != user.id:
        raise HTTPException(404, "Design not found")
    return d


# ------------------------------------------------------------------ library
@app.get("/api/library")
def library(category: Optional[str] = None, q: Optional[str] = None, db: Session = Depends(get_db)):
    stmt = select(Design).where(or_(Design.is_template.is_(True), Design.is_public.is_(True)))
    if category:
        stmt = stmt.where(Design.category == category)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(or_(Design.name.ilike(like), Design.prompt.ilike(like)))
    rows = db.scalars(stmt.order_by(Design.is_template.asc(), Design.created_at.desc(), Design.id.asc())).all()
    return [design_out(d) for d in rows]


@app.get("/api/meta")
def meta():
    from .ai import _has_credentials
    return {"furniture_types": [t.value for t in FurnitureType], "ai_engine": "claude" if _has_credentials() else "heuristic",
            "stripe_enabled": billing.stripe_enabled(), "version": APP_VERSION}


# ------------------------------------------------------------------ SPA
FRONTEND = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if FRONTEND.exists():
    app.mount("/assets", StaticFiles(directory=FRONTEND / "assets"), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(404)
        f = FRONTEND / full_path
        if full_path and f.is_file():
            return FileResponse(f)
        return FileResponse(FRONTEND / "index.html")
