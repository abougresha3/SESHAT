import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, prettyType } from '../api.js'

export default function Library() {
  const [items, setItems] = useState(null)
  const [cat, setCat] = useState('')
  const [q, setQ] = useState('')
  const [types, setTypes] = useState([])

  useEffect(() => { api('/meta').then((m) => setTypes(m.furniture_types)).catch(() => {}) }, [])
  useEffect(() => {
    const t = setTimeout(() => {
      const qs = new URLSearchParams()
      if (cat) qs.set('category', cat)
      if (q) qs.set('q', q)
      api(`/library?${qs}`).then(setItems).catch(() => setItems([]))
    }, 200)
    return () => clearTimeout(t)
  }, [cat, q])

  return (
    <div className="page wrap">
      <h1>Library</h1>
      <p className="muted">Parametric, CNC-ready templates. Open one to inspect parts, or remix it with your own photo and prompt.</p>
      <div className="filters">
        <input type="search" placeholder="Search designs…" value={q} onChange={(e) => setQ(e.target.value)} />
        <div className="chips">
          <button className={`chip ${!cat ? 'on' : ''}`} onClick={() => setCat('')}>All</button>
          {types.map((t) => <button key={t} className={`chip ${cat === t ? 'on' : ''}`} onClick={() => setCat(t)}>{prettyType(t)}</button>)}
        </div>
      </div>
      {items === null ? <p className="muted">Loading…</p> : items.length === 0 ? <p className="muted">No designs match.</p> : (
        <div className="grid cards">
          {items.map((d) => (
            <div className="card lib-card" key={d.id}>
              <Link to={`/designs/${d.id}`} className="thumb" dangerouslySetInnerHTML={{ __html: d.thumbnail_svg }} />
              <div className="lib-meta">
                <strong>{d.name}</strong>
                <span className="muted">{prettyType(d.category)} · {d.dimensions.width}×{d.dimensions.depth}×{d.dimensions.height} mm</span>
                <span className="muted small">{d.stats.parts} parts · {d.stats.sheets} sheets · {d.material}</span>
              </div>
              <div className="row gap sm-pad">
                <Link className="btn ghost sm" to={`/designs/${d.id}`}>Inspect</Link>
                <Link className="btn sm" to={`/studio?template=${d.id}`}>Remix</Link>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
