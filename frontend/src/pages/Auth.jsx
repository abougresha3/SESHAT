import { useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api } from '../api.js'
import { useAuth } from '../App.jsx'

export default function Auth({ mode }) {
  const { login } = useAuth()
  const nav = useNavigate()
  const [f, setF] = useState({ email: '', password: '', name: '' })
  const [err, setErr] = useState('')
  const [busy, setBusy] = useState(false)
  const reg = mode === 'register'

  const submit = async (e) => {
    e.preventDefault()
    setErr(''); setBusy(true)
    try {
      const r = await api(`/auth/${reg ? 'register' : 'login'}`, { method: 'POST', body: reg ? f : { email: f.email, password: f.password } })
      login(r.token, r.user)
      nav('/studio')
    } catch (e2) { setErr(e2.message) } finally { setBusy(false) }
  }

  return (
    <div className="page narrow">
      <form className="card form" onSubmit={submit}>
        <h1>{reg ? 'Create your account' : 'Welcome back'}</h1>
        <p className="muted">{reg ? 'Start with 3 free AI designs every month.' : 'Log in to your studio.'}</p>
        {reg && (
          <label>Name<input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} autoComplete="name" /></label>
        )}
        <label>Email<input type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} autoComplete="email" /></label>
        <label>Password<input type="password" required minLength={8} value={f.password}
          onChange={(e) => setF({ ...f, password: e.target.value })} autoComplete={reg ? 'new-password' : 'current-password'} /></label>
        {err && <div className="alert error">{err}</div>}
        <button className="btn full" disabled={busy}>{busy ? 'Please wait…' : reg ? 'Create account' : 'Log in'}</button>
        <p className="muted small center">
          {reg ? <>Already have an account? <Link to="/login">Log in</Link></> : <>New here? <Link to="/register">Create an account</Link></>}
        </p>
      </form>
    </div>
  )
}
