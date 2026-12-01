const HOLE_COLORS = { confirmat: '#2f6fdb', shelf_pin: '#2e9d57', hinge_cup: '#b4359b', rod: '#0e8a9a' }

export default function PartSVG({ panel, size = 220 }) {
  const w = panel.cut_length
  const h = panel.cut_width
  const pad = Math.max(w, h) * 0.12
  return (
    <svg viewBox={`${-pad} ${-pad} ${w + pad * 2} ${h + pad * 2}`} width="100%" style={{ maxHeight: size }} role="img"
      aria-label={`${panel.name} cut outline`}>
      <g transform={`translate(0 ${h}) scale(1 -1)`}>
        {panel.outline
          ? <polygon points={panel.outline.map(([u, v]) => `${u},${v}`).join(' ')} fill={panel.color} fillOpacity=".35" stroke="#c0392b" strokeWidth={Math.max(w, h) / 160} />
          : <rect x="0" y="0" width={w} height={h} fill={panel.color} fillOpacity=".35" stroke="#c0392b" strokeWidth={Math.max(w, h) / 160} />}
        {panel.holes.map((o, i) => (
          <circle key={i} cx={o.x} cy={o.y} r={o.diameter / 2} fill="none" stroke={HOLE_COLORS[o.kind] || '#333'}
            strokeWidth={Math.max(w, h) / 260} />
        ))}
      </g>
      <text x={w / 2} y={h + pad * 0.75} textAnchor="middle" fontSize={pad * 0.45} fill="currentColor">{w.toFixed(0)} mm</text>
      <text x={-pad * 0.45} y={h / 2} textAnchor="middle" fontSize={pad * 0.45} fill="currentColor"
        transform={`rotate(-90 ${-pad * 0.45} ${h / 2})`}>{h.toFixed(0)} mm</text>
    </svg>
  )
}

export function HoleLegend() {
  return (
    <div className="legend">
      <span><i style={{ background: '#c0392b' }} />Profile cut</span>
      <span><i style={{ background: HOLE_COLORS.confirmat }} />Ø7 confirmat (through)</span>
      <span><i style={{ background: HOLE_COLORS.shelf_pin }} />Ø5×12 shelf pin</span>
      <span><i style={{ background: HOLE_COLORS.hinge_cup }} />Ø35×13 hinge cup</span>
      <span><i style={{ background: HOLE_COLORS.rod }} />Ø10 rod (through)</span>
    </div>
  )
}
