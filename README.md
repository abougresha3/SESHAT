# Seshat

AI platform that turns a **reference photo + prompt** into a parametric, CNC-ready furniture design and exports:

| Output | Files |
|---|---|
| Rhino / Grasshopper | `.3dm` (layered solids + flat CNC layout) and a Grasshopper Python component (`*_grasshopper.py`) with explode / layout / section inputs |
| SketchUp | `.rb` builder script (named groups + materials → *Save As* `.skp`) and `.dae` (imports natively) |
| 3ds Max | `.ms` MAXScript builder (named boxes, physical materials, mm units → *Save As* `.max`) and `.obj/.mtl` |
| CNC (all designs) | one **DXF per part** (CUT_OUTSIDE / DRILL_CONFIRMAT / DRILL_SHELF_PIN / POCKET_HINGE / LABEL layers), **nested sheet DXFs** (2440×1220), front/side/top drawings DXF, `cut_list.csv` |

Two construction modes, chosen by the AI from the photo and brief:
- **Flat panels**: cabinets, sideboards, shelving, wardrobes, tables, desks, beds, with confirmat, shelf-pin and hinge-cup drilling.
- **Curved ribs**: sculptural, wavy or slatted pieces (e.g. a wave lounge chair). The AI traces the side silhouette; Seshat cuts identical plywood ribs to that curve, spaces them across the width, and drills them for M8 threaded rods + spacer tubes (listed in the cut list).

**Match reference (accuracy guarantee):** after generating from a photo, the design opens on a *Match reference* tab. The rib's exact cut outline is drawn over the user's photo; they frame the piece with a box, drag the curve points onto the silhouette, set the band depth and real size, and save. The model, CAD files and CNC plans regenerate from that trace. With `ANTHROPIC_API_KEY` set, Claude pre-places the box and curve; without it, the user traces from a preset. Available on every plan.

Plus: public **library** of remixable templates, accounts, **monthly subscriptions** (Starter free / Pro $29 / Studio $79) with quotas and format gating, parametric re-editing, 3D viewer with exploded view.

## Architecture

```
frontend/  React 19 + Vite + three.js   (Landing, Studio, Design viewer, Library, Pricing, Billing)
backend/   FastAPI + SQLAlchemy
  app/ai.py          photo+prompt → FurnitureSpec (Claude vision, structured output; offline fallback parser)
  app/spec.py        parametric spec schema (mm)
  app/geometry.py    spec → sheet panels in 3D + joinery (confirmat, 32 mm shelf-pin rows, hinge cups)
  app/exporters/     models3d.py (Rhino/SketchUp/3ds Max), cnc.py (DXF, nesting, drawings, cut list)
  app/billing.py     plans, Stripe Checkout / portal / webhook (demo mode without keys)
  app/main.py        REST API + serves the built SPA
```

## Demo deployment (free, one click)

[![Deploy to Render](https://render.com/images/deploy-to-render-button.svg)](https://render.com/deploy?repo=https://github.com/abougresha3/SESHAT)

Uses `render.yaml` (Docker, free plan). Leave the Stripe fields empty for demo billing; add `ANTHROPIC_API_KEY` to enable Claude photo reading. The free plan sleeps after inactivity and has no persistent disk, so test accounts and designs reset on restart.

## Run locally

```bash
cd backend && pip install -r requirements.txt
cd frontend && npm install && npm run build
cd backend && uvicorn app.main:app --port 8000      # open http://localhost:8000
```

For frontend hot-reload: `npm run dev` in `frontend/` (proxies `/api` to :8000) → http://localhost:5173.

Or with Docker: `docker build -t seshat . && docker run -p 8000:8000 --env-file backend/.env seshat`

## Configuration (`backend/.env.example`)

- `ANTHROPIC_API_KEY` – enables Claude vision (reads the photo, estimates proportions, picks bays/drawers/doors). Without it an offline keyword/dimension parser is used.
- `STRIPE_SECRET_KEY`, `STRIPE_WEBHOOK_SECRET`, `STRIPE_PRICE_PRO`, `STRIPE_PRICE_STUDIO` – live monthly billing. Point a Stripe webhook at `/api/billing/webhook` (events: `checkout.session.completed`, `customer.subscription.updated`, `customer.subscription.deleted`). Without keys, plans activate instantly (demo mode, flagged in the UI).
- `SESHAT_SECRET` – JWT signing key (set this in production).
- `DATABASE_URL` – defaults to SQLite; any SQLAlchemy URL (e.g. Postgres) works.

## Notes on native file formats

`.gh`, `.skp` and `.max` are closed binary formats that can only be written by the vendors' own SDKs/apps. Seshat ships the open equivalents above (native `.3dm`, builder scripts that create the native model in one click, plus DAE/OBJ). To emit `.gh/.skp/.max` directly server-side, add a worker running Rhino.Compute, the SketchUp C SDK, or `3dsmaxbatch.exe` that executes the generated scripts and saves the file.

## API (summary)

`POST /api/auth/register|login`, `GET /api/auth/me` ·
`POST /api/designs` (multipart: prompt, image, formats, optional dims/type/material/template_id) ·
`GET/PUT/DELETE /api/designs/{id}` · `GET /api/designs/{id}/download/{rhino|sketchup|3dsmax|cnc|all}` ·
`POST /api/designs/{id}/publish` · `GET /api/library` · `GET /api/billing/plans` · `POST /api/billing/checkout|portal|webhook`
