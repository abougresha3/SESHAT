import { useEffect, useMemo, useRef, useState } from 'react'
import { api } from '../api.js'

// ---- curve maths: mirrors backend/app/geometry.py (_catmull, _band_outline, _ribbed) so the
// overlay on the photo is exactly the outline that will be cut.
function catmull(points, samples = 10) {
  if (points.length < 3) return points
  const pts = [points[0], ...points, points[points.length - 1]]
  const out = []
  for (let i = 1; i < pts.length - 2; i++) {
    const [p0, p1, p2, p3] = [pts[i - 1], pts[i], pts[i + 1], pts[i + 2]]
    for (let s = 0; s < samples; s++) {
      const t = s / samples, t2 = t * t, t3 = t2 * t
      out.push([0, 1].map((k) => 0.5 * (2 * p1[k] + (-p0[k] + p2[k]) * t + (2 * p0[k] - 5 * p1[k] + 4 * p2[k] - p3[k]) * t2
        + (-p0[k] + 3 * p1[k] - 3 * p2[k] + p3[k]) * t3)))
    }
  }
  out.push(points[points.length - 1])
  return out.filter((q, i) => i === 0 || Math.hypot(q[0] - out[i - 1][0], q[1] - out[i - 1][1]) > 2)
}

function bandOutline(center, half) {
  const n = center.length
  const normals = center.map((_, i) => {
    const a = center[Math.max(i - 1, 0)], b = center[Math.min(i + 1, n - 1)]
    const dx = b[0] - a[0], dy = b[1] - a[1], L = Math.hypot(dx, dy) || 1
    return [-dy / L, dx / L]
  })
  const left = center.map((c, i) => [c[0] + normals[i][0] * half, c[1] + normals[i][1] * half])
  const right = center.map((c, i) => [c[0] - normals[i][0] * half, c[1] - normals[i][1] * half])
  const cap = (c, nrm) => {
    const a0 = Math.atan2(nrm[1], nrm[0])
    return Array.from({ length: 7 }, (_, k) => {
      const a = a0 - (Math.PI * (k + 1)) / 8
      return [c[0] + Math.cos(a) * half, c[1] + Math.sin(a) * half]
    })
  }
  return [...left, ...cap(center[n - 1], normals[n - 1]), ...right.reverse(), ...cap(center[0], [-normals[0][0], -normals[0][1]])]
}

const clamp = (v, a, b) => Math.min(b, Math.max(a, v))
const DEFAULT_BOX = { x: 0.15, y: 0.15, w: 0.7, h: 0.7 }

export default function ProfileTracer({ design, onSaved }) {
  const s = design.spec
  const [imgUrl, setImgUrl] = useState(null)
  const [ratio, setRatio] = useState(0.75) // image height / width
  const [box, setBox] = useState(s.ref_box || DEFAULT_BOX)
  const [flip, setFlip] = useState(!!s.ref_flip)
  const [pts, setPts] = useState(() => (s.profile?.length >= 3 ? s.profile.map((p) => ({ ...p })) : []))
  const [dims, setDims] = useState({ width: s.width, depth: s.depth, height: s.height })
  const [band, setBand] = useState(s.band_width || 80)
  const [gap, setGap] = useState(s.rib_gap || 25)
  const [keepRatio, setKeepRatio] = useState(true)
  const [mode, setMode] = useState(s.profile?.length >= 3 ? 'move' : 'add')
  const [opacity, setOpacity] = useState(0.55)
  const [history, setHistory] = useState([])
  const [busy, setBusy] = useState(false)
  const [msg, setMsg] = useState(null)
  const svgRef = useRef(null)
  const drag = useRef(null)
  const fileRef = useRef(null)

  // load the private reference image (auth header -> blob URL)
  useEffect(() => {
    let url
    if (!design.has_reference) { setImgUrl(null); return }
    api(`/designs/${design.id}/reference`, { raw: true }).then((r) => r.blob()).then((b) => {
      url = URL.createObjectURL(b)
      const im = new Image()
      im.onload = () => setRatio(im.naturalHeight / im.naturalWidth)
      im.src = url
      setImgUrl(url)
    }).catch(() => setImgUrl(null))
    return () => url && URL.revokeObjectURL(url)
  }, [design.id, design.has_reference])

  // SVG space: 1000 wide, 1000*ratio tall
  const VW = 1000, VH = 1000 * ratio
  const effBand = Math.min(band, dims.depth / 3, dims.height / 3)

  // keep real-world proportions tied to the box drawn on the photo
  useEffect(() => {
    if (!keepRatio) return
    const h = Math.round(dims.depth * (box.h * ratio) / box.w)
    if (Number.isFinite(h) && Math.abs(h - dims.height) > 1) setDims((d) => ({ ...d, height: clamp(h, 150, 2800) }))
  }, [box, ratio, keepRatio, dims.depth]) // eslint-disable-line

  // normalised profile point <-> svg coords
  const toSvg = ({ y, z }) => {
    const cy = effBand / 2 + y * (dims.depth - effBand), cz = effBand / 2 + z * (dims.height - effBand)
    const fx = flip ? 1 - cy / dims.depth : cy / dims.depth
    return [(box.x + fx * box.w) * VW, (box.y + (1 - cz / dims.height) * box.h) * VH]
  }
  const fromSvg = ([sx, sy]) => {
    let fx = (sx / VW - box.x) / box.w
    if (flip) fx = 1 - fx
    const cz = (1 - (sy / VH - box.y) / box.h) * dims.height
    return {
      y: clamp((fx * dims.depth - effBand / 2) / (dims.depth - effBand), 0, 1),
      z: clamp((cz - effBand / 2) / (dims.height - effBand), 0, 1),
    }
  }
  const mmToSvg = ([cy, cz]) => {
    const fx = flip ? 1 - cy / dims.depth : cy / dims.depth
    return [(box.x + fx * box.w) * VW, (box.y + (1 - cz / dims.height) * box.h) * VH]
  }

  const outlinePath = useMemo(() => {
    if (pts.length < 2) return ''
    const ctrl = pts.map((p) => [effBand / 2 + p.y * (dims.depth - effBand), effBand / 2 + p.z * (dims.height - effBand)])
    const ol = bandOutline(catmull(ctrl, 10), effBand / 2).map(mmToSvg)
    return 'M' + ol.map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' L') + ' Z'
  }, [pts, effBand, dims, box, flip, ratio]) // eslint-disable-line

  const centerPath = pts.length >= 2 ? 'M' + catmull(pts.map(toSvg), 8).map(([x, y]) => `${x.toFixed(1)},${y.toFixed(1)}`).join(' L') : ''

  const svgPoint = (e) => {
    const svg = svgRef.current
    const p = svg.createSVGPoint()
    p.x = e.clientX; p.y = e.clientY
    const q = p.matrixTransform(svg.getScreenCTM().inverse())
    return [clamp(q.x, 0, VW), clamp(q.y, 0, VH)]
  }
  const remember = () => setHistory((h) => [...h.slice(-30), { pts: pts.map((p) => ({ ...p })), box: { ...box } }])

  const onDown = (e, kind, index) => {
    e.stopPropagation()
    e.currentTarget.setPointerCapture?.(e.pointerId)
    remember()
    drag.current = { kind, index, start: svgPoint(e), box0: { ...box } }
  }
  const onMove = (e) => {
    const d = drag.current
    if (!d) return
    const [x, y] = svgPoint(e)
    if (d.kind === 'pt') {
      setPts((ps) => ps.map((p, i) => (i === d.index ? fromSvg([x, y]) : p)))
    } else if (d.kind === 'tl') {
      const x1 = d.box0.x + d.box0.w, y1 = d.box0.y + d.box0.h
      const nx = Math.min(x / VW, x1 - 0.05), ny = Math.min(y / VH, y1 - 0.05)
      setBox({ x: nx, y: ny, w: x1 - nx, h: y1 - ny })
    } else if (d.kind === 'br') {
      setBox((b) => ({ ...b, w: Math.max(0.05, x / VW - b.x), h: Math.max(0.05, y / VH - b.y) }))
    } else if (d.kind === 'box') {
      const dx = (x - d.start[0]) / VW, dy = (y - d.start[1]) / VH
      setBox({ ...d.box0, x: clamp(d.box0.x + dx, 0, 1 - d.box0.w), y: clamp(d.box0.y + dy, 0, 1 - d.box0.h) })
    }
  }
  const onUp = () => { drag.current = null }

  const onBackgroundClick = (e) => {
    if (mode !== 'add' || drag.current) return
    const q = svgPoint(e)
    const np = fromSvg(q)
    remember()
    setPts((ps) => {
      if (ps.length < 2) return [...ps, np]
      // insert into the nearest segment, or extend from the nearest end
      const sv = ps.map(toSvg)
      let best = { d: Math.hypot(q[0] - sv[sv.length - 1][0], q[1] - sv[sv.length - 1][1]), at: ps.length }
      const dFirst = Math.hypot(q[0] - sv[0][0], q[1] - sv[0][1])
      if (dFirst < best.d) best = { d: dFirst, at: 0 }
      for (let i = 0; i < sv.length - 1; i++) {
        const [ax, ay] = sv[i], [bx, by] = sv[i + 1]
        const L2 = (bx - ax) ** 2 + (by - ay) ** 2 || 1
        const t = clamp(((q[0] - ax) * (bx - ax) + (q[1] - ay) * (by - ay)) / L2, 0, 1)
        if (t <= 0 || t >= 1) continue
        const d = Math.hypot(q[0] - (ax + t * (bx - ax)), q[1] - (ay + t * (by - ay)))
        if (d < best.d) best = { d, at: i + 1 }
      }
      const out = [...ps]
      out.splice(best.at, 0, np)
      return out
    })
  }

  const removePoint = (i) => { remember(); setPts((ps) => ps.filter((_, j) => j !== i)) }
  const undo = () => setHistory((h) => {
    if (!h.length) return h
    const last = h[h.length - 1]
    setPts(last.pts); setBox(last.box)
    return h.slice(0, -1)
  })

  const uploadRef = async (file) => {
    if (!file) return
    const form = new FormData()
    form.append('image', file)
    setBusy(true); setMsg(null)
    try { onSaved(await api(`/designs/${design.id}/reference`, { method: 'POST', form })) } catch (e) { setMsg({ err: true, text: e.message }) }
    setBusy(false)
  }

  const save = async () => {
    if (pts.length < 3) { setMsg({ err: true, text: 'Place at least 3 points along the curve.' }); return }
    setBusy(true); setMsg(null)
    try {
      const d = await api(`/designs/${design.id}/fit`, {
        method: 'PUT',
        body: { profile: pts, ref_box: box, ref_flip: flip, band_width: band, rib_gap: gap, depth: dims.depth, height: dims.height, width: dims.width },
      })
      onSaved(d)
      setMsg({ err: false, text: 'Saved. The 3D model, CAD files and CNC plans were regenerated from your trace.' })
    } catch (e) { setMsg({ err: true, text: e.message }) }
    setBusy(false)
  }

  if (!design.has_reference) {
    return (
      <div className="card tracer-empty">
        <h3>Add your reference photo</h3>
        <p className="muted">Upload a side view of the piece you want. You'll trace its curve on the photo so the model matches it exactly.</p>
        <input ref={fileRef} type="file" accept="image/*" hidden onChange={(e) => uploadRef(e.target.files[0])} />
        <button className="btn" disabled={busy} onClick={() => fileRef.current?.click()}>{busy ? 'Uploading…' : 'Upload reference photo'}</button>
        {msg && <div className={`alert ${msg.err ? 'error' : 'success'}`}>{msg.text}</div>}
      </div>
    )
  }

  const [tlx, tly] = [box.x * VW, box.y * VH]
  const [brx, bry] = [(box.x + box.w) * VW, (box.y + box.h) * VH]
  const r = 9

  return (
    <div className="tracer">
      <div className="card tracer-help">
        <strong>Match the model to your photo</strong>
        <ol>
          <li>Drag the <span className="key box-key">orange box</span> corners so it tightly frames the furniture.</li>
          <li>Place points along the <em>middle</em> of the curved band, end to end. Click to add, drag to move, double-click to delete.</li>
          <li>Adjust band depth until the shaded shape covers the slats in the photo, then save.</li>
        </ol>
      </div>
      <div className="tracer-grid">
        <div className="card tracer-stage">
          <div className="tracer-canvas" style={{ aspectRatio: `${1 / ratio}` }}>
            {imgUrl && <img src={imgUrl} alt="Reference" draggable={false} />}
            <svg ref={svgRef} viewBox={`0 0 ${VW} ${VH}`} preserveAspectRatio="none"
              onPointerMove={onMove} onPointerUp={onUp} onPointerLeave={onUp} onClick={onBackgroundClick}
              className={mode === 'add' ? 'adding' : ''}>
              <rect x={tlx} y={tly} width={brx - tlx} height={bry - tly} className="t-box"
                onPointerDown={(e) => mode === 'move' && onDown(e, 'box')} />
              {outlinePath && <path d={outlinePath} className="t-band" style={{ fillOpacity: opacity }} />}
              {centerPath && <path d={centerPath} className="t-center" />}
              {pts.map((p, i) => {
                const [x, y] = toSvg(p)
                return (
                  <g key={i} onPointerDown={(e) => onDown(e, 'pt', i)} onDoubleClick={(e) => { e.stopPropagation(); removePoint(i) }}
                    onClick={(e) => e.stopPropagation()} className="t-pt">
                    <circle cx={x} cy={y} r={r + 6} fill="transparent" />
                    <circle cx={x} cy={y} r={r} className={i === 0 ? 'first' : i === pts.length - 1 ? 'last' : ''} />
                    <text x={x} y={y - 14} textAnchor="middle">{i + 1}</text>
                  </g>
                )
              })}
              {[['tl', tlx, tly], ['br', brx, bry]].map(([k, x, y]) => (
                <rect key={k} x={x - 10} y={y - 10} width="20" height="20" className="t-handle"
                  onPointerDown={(e) => onDown(e, k)} onClick={(e) => e.stopPropagation()} />
              ))}
              <text x={flip ? brx - 6 : tlx + 6} y={bry - 8} textAnchor={flip ? 'end' : 'start'} className="t-front">FRONT</text>
            </svg>
          </div>
          <div className="tracer-tools">
            <div className="seg">
              <button className={mode === 'add' ? 'on' : ''} onClick={() => setMode('add')}>+ Add points</button>
              <button className={mode === 'move' ? 'on' : ''} onClick={() => setMode('move')}>Move</button>
            </div>
            <button className="btn ghost sm" onClick={undo} disabled={!history.length}>Undo</button>
            <button className="btn ghost sm" onClick={() => { remember(); setPts([]); setMode('add') }}>Clear curve</button>
            <button className="btn ghost sm" onClick={() => setFlip(!flip)}>Front is on the {flip ? 'right' : 'left'} ⇄</button>
            <label className="row gap small">Overlay
              <input type="range" min="0.1" max="0.9" step="0.05" value={opacity} onChange={(e) => setOpacity(+e.target.value)} />
            </label>
          </div>
        </div>
        <div className="card tracer-side">
          <h3>Real-world size</h3>
          <div className="adv one">
            <label>Width across ribs (mm)<input type="number" value={dims.width} onChange={(e) => setDims({ ...dims, width: +e.target.value })} /></label>
            <label>Depth, front to back (mm)<input type="number" value={dims.depth} onChange={(e) => setDims({ ...dims, depth: +e.target.value })} /></label>
            <label>Height (mm)<input type="number" value={dims.height} disabled={keepRatio} onChange={(e) => setDims({ ...dims, height: +e.target.value })} /></label>
            <label className="row gap small check"><input type="checkbox" checked={keepRatio} onChange={(e) => setKeepRatio(e.target.checked)} />Height follows the photo's proportions</label>
            <label>Band depth of each rib (mm)<input type="range" min="30" max="200" value={band} onChange={(e) => setBand(+e.target.value)} /><span className="small">{band} mm</span></label>
            <label>Gap between ribs (mm)<input type="number" min="3" max="300" value={gap} onChange={(e) => setGap(+e.target.value)} /></label>
          </div>
          <p className="muted small">{pts.length} points · ≈ {Math.max(2, Math.floor((dims.width + gap) / (s.thickness + gap)))} ribs of {s.thickness} mm</p>
          {msg && <div className={`alert ${msg.err ? 'error' : 'success'}`}>{msg.text}</div>}
          <button className="btn full lg" disabled={busy || pts.length < 3} onClick={save}>{busy ? 'Regenerating…' : 'Save & regenerate model'}</button>
          <button className="link-btn small" onClick={() => fileRef.current?.click()}>Replace reference photo</button>
          <input ref={fileRef} type="file" accept="image/*" hidden onChange={(e) => uploadRef(e.target.files[0])} />
        </div>
      </div>
    </div>
  )
}
