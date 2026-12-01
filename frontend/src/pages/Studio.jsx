import { useEffect, useRef, useState } from 'react'
import { Link, useNavigate, useSearchParams } from 'react-router-dom'
import { FORMAT_INFO, api, prettyType } from '../api.js'
import { useAuth } from '../App.jsx'

const EXAMPLES = [
  'Mid-century walnut sideboard, 1800 wide, doors either side and 3 drawers in the middle, on legs',
  'Japandi oak TV unit 1600x400x480 with an open centre bay',
  'Birch plywood bookcase, 3 bays, 5 shelves each, 2000 tall',
  'Minimal white desk 1400 wide with slab legs',
]

export default function Studio() {
  const { user, refresh } = useAuth()
  const nav = useNavigate()
  const [params] = useSearchParams()
  const templateId = params.get('template')
  const [template, setTemplate] = useState(null)
  const [meta, setMeta] = useState(null)
  const [prompt, setPrompt] = useState('')
  const [image, setImage] = useState(null)
  const [preview, setPreview] = useState(null)
  const [formats, setFormats] = useState(['sketchup'])
  const [adv, setAdv] = useState({ furniture_type: '', width: '', depth: '', height: '', thickness: '', material: '' })
  const [showAdv, setShowAdv] = useState(false)
  const [busy, setBusy] = useState(false)
  const [err, setErr] = useState('')
  const [mine, setMine] = useState([])
  const fileRef = useRef(null)
  const allowed = user?.entitlements.formats || []

  useEffect(() => {
    api('/meta').then(setMeta).catch(() => {})
    api('/designs').then(setMine).catch(() => {})
  }, [])
  useEffect(() => {
    if (templateId) api(`/designs/${templateId}`).then(setTemplate).catch(() => setTemplate(null))
  }, [templateId])
  useEffect(() => { setFormats((f) => f.filter((x) => allowed.includes(x)).length ? f.filter((x) => allowed.includes(x)) : allowed.slice(0, 1)) }, [user]) // eslint-disable-line

  const pick = (file) => {
    if (!file) return
    if (!file.type.startsWith('image/')) { setErr('Please choose an image file.'); return }
    if (file.size > 8 * 1024 * 1024) { setErr('Image must be under 8 MB.'); return }
    setErr('')
    setImage(file)
    setPreview(URL.createObjectURL(file))
  }

  const toggle = (f) => {
    if (!allowed.includes(f)) return
    setFormats((cur) => (cur.includes(f) ? cur.filter((x) => x !== f) : [...cur, f]))
  }

  const submit = async (e) => {
    e.preventDefault()
    if (!prompt.trim() && !image && !template) { setErr('Add a reference photo, a prompt, or both.'); return }
    if (!formats.length) { setErr('Choose at least one output format.'); return }
    setErr(''); setBusy(true)
    const form = new FormData()
    form.append('prompt', prompt)
    form.append('formats', formats.join(','))
    if (image) form.append('image', image)
    if (template) form.append('template_id', template.id)
    Object.entries(adv).forEach(([k, v]) => { if (v !== '') form.append(k, v) })
    try {
      const d = await api('/designs', { method: 'POST', form })
      await refresh()
      nav(`/designs/${d.id}${image ? '?tab=match' : ''}`)
    } catch (e2) { setErr(e2.message); setBusy(false) }
  }

  const u = user.usage
  return (
    <div className="page wrap studio">
      <div className="row between baseline wrap-row">
        <div>
          <h1>Design studio</h1>
          <p className="muted">Reference photo + prompt → parametric model → CAD files and CNC plans.</p>
        </div>
        <div className="usage card">
          <span>{u.limit == null ? `${u.used} designs this month · unlimited` : `${u.used} / ${u.limit} designs this month`}</span>
          {u.limit != null && <div className="bar"><i style={{ width: `${Math.min(100, (u.used / u.limit) * 100)}%` }} /></div>}
          {meta && <span className="muted small">AI engine: {meta.ai_engine === 'claude' ? 'Claude vision' : 'offline parser (set ANTHROPIC_API_KEY)'}</span>}
        </div>
      </div>

      <form className="studio-grid" onSubmit={submit}>
        <div className="card">
          <h3>1 · Reference photo</h3>
          <div className={`drop ${preview ? 'has' : ''}`} onClick={() => fileRef.current?.click()}
            onDragOver={(e) => e.preventDefault()} onDrop={(e) => { e.preventDefault(); pick(e.dataTransfer.files[0]) }}
            role="button" tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && fileRef.current?.click()}>
            {preview ? <img src={preview} alt="Reference" /> : (
              <div><strong>Drop an image here</strong><br /><span className="muted">or click to browse · JPG, PNG, WEBP · max 8 MB</span></div>
            )}
          </div>
          <input ref={fileRef} type="file" accept="image/*" hidden onChange={(e) => pick(e.target.files[0])} />
          {preview && <button type="button" className="btn ghost sm" onClick={() => { setImage(null); setPreview(null) }}>Remove photo</button>}
          {template && (
            <div className="template-chip">
              <div className="mini-thumb" dangerouslySetInnerHTML={{ __html: template.thumbnail_svg }} />
              <div><span className="muted small">Remixing template</span><br /><strong>{template.name}</strong></div>
              <Link to="/studio" className="small">clear</Link>
            </div>
          )}
        </div>

        <div className="card">
          <h3>2 · Describe it</h3>
          <textarea rows={6} value={prompt} onChange={(e) => setPrompt(e.target.value)}
            placeholder="Style, size, material, number of drawers/shelves/doors, base type…" />
          <div className="chips">
            {EXAMPLES.map((x) => <button type="button" key={x} className="chip" onClick={() => setPrompt(x)}>{x.slice(0, 42)}…</button>)}
          </div>
          <button type="button" className="link-btn" onClick={() => setShowAdv(!showAdv)}>{showAdv ? '− Hide' : '+ Exact'} dimensions &amp; material</button>
          {showAdv && (
            <div className="adv">
              <label>Type
                <select value={adv.furniture_type} onChange={(e) => setAdv({ ...adv, furniture_type: e.target.value })}>
                  <option value="">Let AI decide</option>
                  {meta?.furniture_types.map((t) => <option key={t} value={t}>{prettyType(t)}</option>)}
                </select>
              </label>
              {['width', 'depth', 'height', 'thickness'].map((k) => (
                <label key={k}>{k[0].toUpperCase() + k.slice(1)} (mm)
                  <input type="number" min="0" value={adv[k]} onChange={(e) => setAdv({ ...adv, [k]: e.target.value })} />
                </label>
              ))}
              <label>Material<input value={adv.material} placeholder="e.g. Birch plywood" onChange={(e) => setAdv({ ...adv, material: e.target.value })} /></label>
            </div>
          )}
        </div>

        <div className="card">
          <h3>3 · Output</h3>
          <div className="formats">
            {Object.entries(FORMAT_INFO).map(([k, info]) => {
              const locked = !allowed.includes(k)
              return (
                <label key={k} className={`format ${formats.includes(k) ? 'on' : ''} ${locked ? 'locked' : ''}`}>
                  <input type="checkbox" checked={formats.includes(k)} disabled={locked} onChange={() => toggle(k)} />
                  <div><strong>{info.label}</strong><span className="muted small">{info.files}</span></div>
                  {locked && <Link to="/pricing" className="lock">Pro</Link>}
                </label>
              )
            })}
            <div className="format on fixed">
              <input type="checkbox" checked readOnly />
              <div><strong>CNC 2D plans</strong><span className="muted small">DXF per part · nested sheets · drawings · cut list{!user.entitlements.cnc_dxf && ' (download on Pro)'}</span></div>
            </div>
          </div>
          {err && <div className="alert error">{err} {err.includes('limit') || err.includes('plan') ? <Link to="/pricing">Upgrade</Link> : null}</div>}
          <button className="btn full lg" disabled={busy}>{busy ? 'Designing… (up to a minute)' : 'Generate design'}</button>
        </div>
      </form>

      {mine.length > 0 && (
        <section className="section">
          <h2>Your designs</h2>
          <div className="grid cards">
            {mine.map((d) => (
              <Link to={`/designs/${d.id}`} className="card lib-card" key={d.id}>
                <div className="thumb" dangerouslySetInnerHTML={{ __html: d.thumbnail_svg }} />
                <div className="lib-meta"><strong>{d.name}</strong>
                  <span className="muted">{prettyType(d.category)} · {new Date(d.created_at).toLocaleDateString()}</span></div>
              </Link>
            ))}
          </div>
        </section>
      )}
    </div>
  )
}
