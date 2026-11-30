import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../api.js'
import { useAuth } from '../App.jsx'

export default function Pricing() {
  const { user, refresh } = useAuth()
  const nav = useNavigate()
  const [data, setData] = useState(null)
  const [busy, setBusy] = useState('')
  const [err, setErr] = useState('')
  useEffect(() => { api('/billing/plans').then(setData).catch((e) => setErr(e.message)) }, [])

  const choose = async (plan) => {
    if (!user) { nav('/register'); return }
    if (plan === 'free') { nav('/billing'); return }
    setBusy(plan); setErr('')
    try {
      const r = await api('/billing/checkout', { method: 'POST', body: { plan } })
      if (r.url.startsWith('http')) window.location.href = r.url
      else { await refresh(); nav(r.url) }
    } catch (e) { setErr(e.message); setBusy('') }
  }

  return (
    <div className="page wrap">
      <div className="center">
        <p className="eyebrow">Monthly subscription · cancel any time</p>
        <h1>Plans for every workshop</h1>
        {data && !data.stripe_enabled && <p className="alert info inline">Demo billing mode: plans activate instantly. Configure Stripe keys on the server for live payments.</p>}
      </div>
      {err && <div className="alert error">{err}</div>}
      <div className="grid pricing">
        {data?.plans.map((p) => {
          const current = user?.plan === p.id
          return (
            <div className={`card plan ${p.id === 'pro' ? 'featured' : ''}`} key={p.id}>
              {p.id === 'pro' && <span className="badge">Most popular</span>}
              <h3>{p.name}</h3>
              <div className="price"><span>${p.price}</span>/month</div>
              <ul>{p.features.map((f) => <li key={f}>{f}</li>)}</ul>
              <button className={`btn full ${p.id === 'pro' ? '' : 'ghost'}`} disabled={current || busy === p.id} onClick={() => choose(p.id)}>
                {current ? 'Current plan' : busy === p.id ? 'Redirecting…' : p.price ? `Choose ${p.name}` : 'Start free'}
              </button>
            </div>
          )
        })}
      </div>
    </div>
  )
}
