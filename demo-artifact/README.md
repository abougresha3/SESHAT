# Seshat: browser demo (claude.ai Artifact)

`seshat.html` is a self-contained, from-scratch build of Seshat that runs entirely in the browser
and is published as a claude.ai Artifact. Live demo: https://claude.ai/artifact/LpiH1cc1AUnbL4VUbp5Eva

- Same parametric engine as the Python backend (parity-tested on all 17 type/construction combinations):
  flat-panel furniture with confirmat, shelf-pin and hinge-cup drilling, and curved-rib sculptural pieces.
- Claude reads the reference photo through the viewer's own claude.ai account (`sample` capability), with an
  offline parser fallback.
- Match reference tracer, 3D viewer, CNC parts, nested sheets, parametric editing, demo subscription plans.
- Downloads: Grasshopper component + OBJ (Rhino), DAE + Ruby builder (SketchUp), MAXScript + OBJ (3ds Max),
  DXF per part, nested sheet DXF/SVG, drawings DXF and cut list. CAD/DXF files are delivered inside .zip files
  because the Artifact file saver only accepts common file types. Rhino .3dm is only produced by the full
  (server) version in `backend/`.
- Designs and plan are stored in the viewer's private claude.ai storage when allowed, otherwise in the browser.
