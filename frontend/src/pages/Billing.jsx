import { useEffect, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { api } from '../api.js'
import { useAuth } from '../App.jsx'

export default function Billing() {
  const { user, refresh } = useAuth()
  const [params] = useSearchParams()
  const [busy, setBusy] = useState(false)
  useEffect(() => { refresh() }, []) // eslint-disable-line

  const manage = async () => {
    setBusy(true)
    const r = await api('/billing/portal', { method: 'POST' })
    if (r.url.startsWith('http')) window.location.href = r.url
    else { await refresh(); setBusy(false) }
  }
  const u = user.usage
  const paid = user.plan !== 'free'

  return (
    <div className="page wrap narrow-wide">
      <h1>Account &amp; billing</h1>
      {params.get('success') && <div className="alert success">Subscription active — welcome to {user.plan_name}!</div>}
      {params.get('canceled') && <div className="alert info">Your subscription has been cancelled.</div>}
      <div className="grid two">
        <div className="card">
          <h3>Plan</h3>
          <p className="big">{user.plan_name}</p>
          <p className="muted small">Status: {paid ? user.subscription_status : 'free tier'}
            {user.current_period_end && <> · renews {new Date(user.current_period_end).toLocaleDateString()}</>}</p>
          <div className="row gap">
            <Link to="/pricing" className="btn">{paid ? 'Change plan' : 'Upgrade'}</Link>
            {paid && <button className="btn ghost" disabled={busy} onClick={manage}>Manage / cancel</button>}
          </div>
        </div>
        <div className="card">
          <h3>Usage this month</h3>
          <p className="big">{u.used}{u.limit != null && <span className="muted"> / {u.limit}</span>}</p>
          {u.limit != null && <div className="bar"><i style={{ width: `${Math.min(100, (u.used / u.limit) * 100)}%` }} /></div>}
          <p className="muted small">Formats: {user.entitlements.formats.join(', ')} · CNC DXF: {user.entitlements.cnc_dxf ? 'yes' : 'no'}</p>
        </div>
      </div>
      <div className="card">
        <h3>Profile</h3>
        <p>{user.name || '—'}<br /><span className="muted">{user.email}</span></p>
      </div>
    </div>
  )
}
