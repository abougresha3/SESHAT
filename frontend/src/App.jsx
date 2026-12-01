import { createContext, useCallback, useContext, useEffect, useState } from 'react'
import { Link, NavLink, Navigate, Route, Routes, useNavigate } from 'react-router-dom'
import { api, getToken, setToken } from './api.js'
import Landing from './pages/Landing.jsx'
import Auth from './pages/Auth.jsx'
import Studio from './pages/Studio.jsx'
import Library from './pages/Library.jsx'
import DesignView from './pages/DesignView.jsx'
import Pricing from './pages/Pricing.jsx'
import Billing from './pages/Billing.jsx'

const AuthCtx = createContext(null)
export const useAuth = () => useContext(AuthCtx)

function Logo() {
  return (
    <Link to="/" className="logo">
      <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden="true">
        <rect x="3" y="6" width="26" height="4" rx="1" fill="currentColor" />
        <rect x="5" y="10" width="4" height="16" fill="currentColor" opacity=".8" />
        <rect x="23" y="10" width="4" height="16" fill="currentColor" opacity=".8" />
        <rect x="9" y="16" width="14" height="3" fill="var(--accent)" />
      </svg>
      <span>Seshat</span>
    </Link>
  )
}

export default function App() {
  const [user, setUser] = useState(null)
  const [ready, setReady] = useState(false)
  const [menu, setMenu] = useState(false)
  const [meta, setMeta] = useState(null)
  useEffect(() => { api('/meta').then(setMeta).catch(() => {}) }, [])
  const nav = useNavigate()

  const refresh = useCallback(async () => {
    if (!getToken()) { setUser(null); setReady(true); return }
    try { setUser(await api('/auth/me')) } catch { setToken(null); setUser(null) }
    setReady(true)
  }, [])
  useEffect(() => { refresh() }, [refresh])

  const login = (token, u) => { setToken(token); setUser(u) }
  const logout = () => { setToken(null); setUser(null); nav('/') }

  const Private = ({ children }) => (!ready ? <div className="page center muted">Loading…</div> : user ? children : <Navigate to="/login" replace />)

  return (
    <AuthCtx.Provider value={{ user, refresh, login, logout }}>
      <header className="topbar">
        <div className="wrap topbar-inner">
          <Logo />
          <button className="burger" onClick={() => setMenu(!menu)} aria-label="Menu">☰</button>
          <nav className={menu ? 'open' : ''} onClick={() => setMenu(false)}>
            <NavLink to="/studio">Studio</NavLink>
            <NavLink to="/library">Library</NavLink>
            <NavLink to="/pricing">Pricing</NavLink>
            {user ? (
              <>
                <NavLink to="/billing" className="plan-chip">{user.plan_name}</NavLink>
                <button className="btn ghost sm" onClick={logout}>Log out</button>
              </>
            ) : (
              <>
                <NavLink to="/login">Log in</NavLink>
                <Link to="/register" className="btn sm">Start free</Link>
              </>
            )}
          </nav>
        </div>
      </header>
      <main>
        <Routes>
          <Route path="/" element={<Landing />} />
          <Route path="/login" element={<Auth mode="login" />} />
          <Route path="/register" element={<Auth mode="register" />} />
          <Route path="/library" element={<Library />} />
          <Route path="/pricing" element={<Pricing />} />
          <Route path="/studio" element={<Private><Studio /></Private>} />
          <Route path="/designs/:id" element={<DesignView />} />
          <Route path="/billing" element={<Private><Billing /></Private>} />
          <Route path="*" element={<div className="page center"><h2>Page not found</h2><Link to="/">Go home</Link></div>} />
        </Routes>
      </main>
      <footer className="footer">
        <div className="wrap footer-inner">
          <Logo />
          <p className="muted">Photo + prompt → parametric furniture → Rhino, SketchUp, 3ds Max and CNC-ready DXF.</p>
          {meta && <p className="muted small version">Version {meta.version} · AI: {meta.ai_engine === 'claude' ? 'Claude (reads photos)' : 'offline (text only)'}</p>}
        </div>
      </footer>
    </AuthCtx.Provider>
  )
}
