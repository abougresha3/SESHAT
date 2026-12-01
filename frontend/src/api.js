const TOKEN_KEY = 'ff_token'

export const getToken = () => {
  try { return localStorage.getItem(TOKEN_KEY) } catch { return null }
}
export const setToken = (t) => {
  try { t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY) } catch { /* ignore */ }
}

export class ApiError extends Error {
  constructor(status, message) { super(message); this.status = status }
}

export async function api(path, { method = 'GET', body, form, raw } = {}) {
  const headers = {}
  const token = getToken()
  if (token) headers.Authorization = `Bearer ${token}`
  let payload
  if (form) payload = form
  else if (body !== undefined) { headers['Content-Type'] = 'application/json'; payload = JSON.stringify(body) }
  const res = await fetch(`/api${path}`, { method, headers, body: payload })
  if (!res.ok) {
    let msg = res.statusText
    try {
      const j = await res.json()
      msg = typeof j.detail === 'string' ? j.detail : (j.detail?.[0]?.msg || msg)
    } catch { /* ignore */ }
    throw new ApiError(res.status, msg)
  }
  if (raw) return res
  return res.json()
}

export async function downloadBundle(designId, what, filename) {
  return saveFrom(`/designs/${designId}/download/${what}`, filename)
}

export async function downloadFile(designId, path, filename) {
  return saveFrom(`/designs/${designId}/file/${path.split('/').map(encodeURIComponent).join('/')}`, filename)
}

async function saveFrom(apiPath, filename) {
  const res = await api(apiPath, { raw: true })
  const blob = await res.blob()
  const url = URL.createObjectURL(blob)
  const a = document.createElement('a')
  a.href = url
  a.download = filename
  document.body.appendChild(a)
  a.click()
  a.remove()
  setTimeout(() => URL.revokeObjectURL(url), 2000)
}

export const FORMAT_INFO = {
  rhino: { label: 'Rhino + Grasshopper', files: '.3dm · GhPython component', short: 'Rhino' },
  sketchup: { label: 'SketchUp', files: '.rb builder · .dae', short: 'SketchUp' },
  '3dsmax': { label: '3ds Max', files: '.ms MAXScript · .obj', short: '3ds Max' },
}

export const formatBytes = (n) => (n < 1024 ? `${n} B` : n < 1048576 ? `${(n / 1024).toFixed(0)} KB` : `${(n / 1048576).toFixed(1)} MB`)

export const prettyType = (t) => (t || '').replace(/_/g, ' ').replace(/\b\w/g, (c) => c.toUpperCase())
