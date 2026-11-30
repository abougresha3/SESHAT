import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api, prettyType } from '../api.js'
import { useAuth } from '../App.jsx'

const STEPS = [
  { n: '01', t: 'Upload a reference', d: 'Drop a photo of a piece you love — a showroom shot, a sketch, a Pinterest find.' },
  { n: '02', t: 'Describe the brief', d: '“Walnut sideboard, 1800 wide, three drawers in the middle, slim legs.” Dimensions you give are respected exactly.' },
  { n: '03', t: 'AI builds it parametrically', d: 'Every part is a real sheet panel with joinery: confirmat holes, shelf-pin rows, hinge cups.' },
  { n: '04', t: 'Export & cut', d: 'Get Rhino + Grasshopper, SketchUp or 3ds Max files, plus a DXF for every part and nested sheets for the CNC.' },
]

export default function Landing() {
  const { user } = useAuth()
  const [lib, setLib] = useState([])
  useEffect(() => { api('/library').then((d) => setLib(d)).catch(() => {}) }, [])

  return (
    <>
      <section className="hero">
        <div className="wrap hero-inner">
          <div>
            <p className="eyebrow">AI furniture design → CNC production</p>
            <h1>From a photo to a cut-ready sheet in minutes.</h1>
            <p className="lead">FormForge turns reference photos and prompts into parametric furniture models for
              Rhino &amp; Grasshopper, SketchUp and 3ds Max — and exports a 2D DXF plan for every part,
              ready for your CNC router.</p>
            <div className="row gap">
              <Link className="btn lg" to={user ? '/studio' : '/register'}>Start designing — free</Link>
              <Link className="btn ghost lg" to="/library">Browse the library</Link>
            </div>
            <ul className="ticks">
              <li>.3dm + Grasshopper</li><li>SketchUp</li><li>3ds Max</li><li>DXF per part</li><li>Nested sheets</li>
            </ul>
          </div>
          <div className="hero-art">
            {lib[0] ? <div className="hero-thumb" dangerouslySetInnerHTML={{ __html: lib.find((d) => d.category === 'sideboard')?.thumbnail_svg || lib[0].thumbnail_svg }} /> : <div className="hero-thumb skeleton" />}
            <div className="hero-sheet">
              <div className="sheet-lines" />
              <span>sheet_01_18mm.dxf</span>
            </div>
          </div>
        </div>
      </section>

      <section className="wrap section">
        <h2>How it works</h2>
        <div className="steps">
          {STEPS.map((s) => (
            <div className="card step" key={s.n}><span className="step-n">{s.n}</span><h3>{s.t}</h3><p>{s.d}</p></div>
          ))}
        </div>
      </section>

      <section className="wrap section">
        <div className="row between baseline">
          <h2>From the library</h2>
          <Link to="/library">See all templates →</Link>
        </div>
        <div className="grid cards">
          {lib.slice(0, 6).map((d) => (
            <Link to={`/designs/${d.id}`} className="card lib-card" key={d.id}>
              <div className="thumb" dangerouslySetInnerHTML={{ __html: d.thumbnail_svg }} />
              <div className="lib-meta">
                <strong>{d.name}</strong>
                <span className="muted">{prettyType(d.category)} · {d.dimensions.width}×{d.dimensions.depth}×{d.dimensions.height}</span>
              </div>
            </Link>
          ))}
        </div>
      </section>

      <section className="wrap section">
        <div className="card cta">
          <div>
            <h2>Built for workshops, studios and makers.</h2>
            <p className="muted">Monthly plans from $0. Cancel any time.</p>
          </div>
          <Link to="/pricing" className="btn lg">See pricing</Link>
        </div>
      </section>
    </>
  )
}
