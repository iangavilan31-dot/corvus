// HandDiagnostics — a dev overlay (toggle with D) showing the LIVE tracking
// signals that determine interaction feel: per-hand confidence, grip, openness,
// presence, plus the active mode. Off by default. This is the instrument panel
// for tuning "feel" — when something misfires, the numbers say why.

import { useEffect, useRef, useState } from 'react'
import { getHand, getHandB } from './handTracker'
import { getSpatialMode, getFocusedScale } from './SpatialObjects'

const MONO = "'Share Tech Mono', ui-monospace, monospace"

export default function HandDiagnostics() {
  const [on, setOn] = useState(false)
  const ref = useRef<HTMLPreElement>(null)

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (e.key.toLowerCase() === 'd' && !e.metaKey && !e.ctrlKey) setOn(v => !v)
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  useEffect(() => {
    if (!on) return
    let raf = 0
    const fmt = (n: number) => n.toFixed(2)
    const bar = (v: number) => {
      const filled = Math.round(Math.max(0, Math.min(1, v)) * 10)
      return '█'.repeat(filled) + '·'.repeat(10 - filled)
    }
    const tick = () => {
      const el = ref.current
      if (el) {
        const a = getHand(), b = getHandB()
        const grA = a.grip > 0.5, grB = b.grip > 0.5
        el.innerHTML = [
          `MODE      ${getSpatialMode().toUpperCase()}`,
          `SCALE     ${fmt(getFocusedScale())}×`,
          ``,
          `HAND A    ${a.present > 0.4 ? 'TRACKED' : 'absent '}`,
          ` conf     ${bar(a.confidence)} ${fmt(a.confidence)}`,
          ` grip     ${bar(a.grip)} ${grA ? 'GRAB' : '·'}`,
          ` open     ${bar(a.openness)}`,
          ``,
          `HAND B    ${b.present > 0.4 ? 'TRACKED' : 'absent '}`,
          ` conf     ${bar(b.confidence)} ${fmt(b.confidence)}`,
          ` grip     ${bar(b.grip)} ${grB ? 'GRAB' : '·'}`,
        ].join('\n')
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [on])

  if (!on) return null
  return (
    <pre ref={ref} style={{
      position: 'fixed', top: 26, right: 30, zIndex: 8, margin: 0,
      fontFamily: MONO, fontSize: 11, lineHeight: 1.5, letterSpacing: 0.5,
      color: 'rgba(232,200,144,0.85)',
      background: 'rgba(10,10,12,0.7)',
      border: '1px solid rgba(232,200,144,0.18)',
      borderRadius: 8, padding: '12px 16px',
      backdropFilter: 'blur(12px)', pointerEvents: 'none',
      whiteSpace: 'pre',
    }} />
  )
}
