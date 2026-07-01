// CommandHelp — an in-app cheatsheet (toggle H or ?) of everything you can say
// and do. Off by default. Calm dark-glass panel, restrained type. Exists so the
// system is discoverable — you shouldn't have to remember the magic words.

import { useEffect, useState } from 'react'

const MONO = "'Share Tech Mono', ui-monospace, monospace"
const SANS = "-apple-system, 'Inter', 'Segoe UI', system-ui, sans-serif"

const SECTIONS: { label: string; rows: [string, string][] }[] = [
  { label: 'SUMMON', rows: [
    ['"show my brain"', 'your memory cloud'],
    ['"summon a globe / cube / sphere"', 'a hologram'],
    ['"open notes / youtube / gmail"', 'a panel / app'],
    ['"search lofi" / "youtube lofi"', 'search (reuses open tab)'],
  ]},
  { label: 'HANDS', rows: [
    ['open hand near object', 'hover'],
    ['close hand on it', 'grab'],
    ['move hand', 'move it'],
    ['open hand', 'release'],
    ['point circle at a dot + "open"', 'open that memory'],
  ]},
  { label: 'MANIPULATE (voice-gated)', rows: [
    ['"stretch" + spread two hands', 'resize'],
    ['"rotate" + twist hands', 'rotate'],
    ['"freeze"', 'lock in place'],
    ['"bigger" / "smaller"', 'scale focused object'],
    ['"close the brain" / "clear everything"', 'dismiss'],
  ]},
  { label: 'EXPLAIN REALITY', rows: [
    ['"what am I looking at"', 'NOVA observes + narrates'],
    ['"read this" / "take notes"', 'transcribe / notes'],
    ['"explain this math"', 'explain + visualize'],
  ]},
  { label: 'SIMULATE', rows: [
    ['"simulate gravity / projectile"', 'physics'],
    ['"show an orbit / DNA / vectors"', 'science'],
    ['"graph a sine wave" / "market growth"', 'math / markets'],
  ]},
  { label: 'WORKFLOWS', rows: [
    ['(repeat a sequence 3×)', 'NOVA offers to save'],
    ['"save workflow as morning"', 'save it'],
    ['"run morning"', 'replay it'],
  ]},
  { label: 'KEYS', rows: [
    ['F', 'fullscreen'],
    ['D', 'tracking diagnostics'],
    ['H or ?', 'this help'],
  ]},
]

export default function CommandHelp() {
  const [on, setOn] = useState(false)
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.key === 'h' || e.key === 'H' || e.key === '?') && !e.metaKey && !e.ctrlKey) setOn(v => !v)
      if (e.key === 'Escape') setOn(false)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])
  if (!on) return null
  return (
    <div style={{
      position: 'fixed', inset: 0, zIndex: 9, pointerEvents: 'none',
      display: 'flex', alignItems: 'center', justifyContent: 'center',
      background: 'rgba(4,5,8,0.5)', backdropFilter: 'blur(3px)',
    }}>
      <div style={{
        maxWidth: 720, width: '86%', maxHeight: '82vh', overflow: 'hidden',
        background: 'rgba(12,12,14,0.92)',
        border: '1px solid rgba(232,200,144,0.18)', borderRadius: 14,
        boxShadow: '0 30px 90px rgba(0,0,0,0.65)', padding: '26px 30px',
      }}>
        <div style={{
          fontFamily: MONO, fontSize: 11, letterSpacing: 5, color: 'rgba(232,200,144,0.85)',
          marginBottom: 4,
        }}>NOVA · COMMANDS</div>
        <div style={{ fontFamily: SANS, fontSize: 12, color: 'rgba(225,225,228,0.45)', marginBottom: 20 }}>
          press H to dismiss · speak naturally, NOVA infers intent
        </div>
        <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '18px 36px' }}>
          {SECTIONS.map(s => (
            <div key={s.label}>
              <div style={{
                fontFamily: MONO, fontSize: 9, letterSpacing: 2, textTransform: 'uppercase',
                color: 'rgba(232,200,144,0.7)', marginBottom: 8,
              }}>{s.label}</div>
              <div style={{ display: 'flex', flexDirection: 'column', gap: 5 }}>
                {s.rows.map(([cmd, desc], i) => (
                  <div key={i} style={{ display: 'flex', justifyContent: 'space-between', gap: 12 }}>
                    <span style={{ fontFamily: SANS, fontSize: 12, color: 'rgba(240,240,244,0.9)' }}>{cmd}</span>
                    <span style={{ fontFamily: SANS, fontSize: 11, color: 'rgba(200,200,206,0.5)', textAlign: 'right', flexShrink: 0 }}>{desc}</span>
                  </div>
                ))}
              </div>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
