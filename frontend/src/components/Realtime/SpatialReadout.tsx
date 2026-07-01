// SpatialReadout — NOVA's understanding of reality, manifested as ambient
// cinematic text in your space. NOT a panel, NOT a chatbot box: no window
// chrome, no title bar, no close button. It fades in over the room like the
// intelligence is narrating what it sees, then quietly fades away.
//
// Driven by `corvus_explain` window events:
//   { status: 'loading' }                       → a calm "looking…" shimmer
//   { status: 'done', title, text }             → the readout fades in (+TTS)
//   { status: 'fail', text }                    → a brief, quiet failure line

import { useEffect, useRef, useState } from 'react'

type ReadoutState =
  | { phase: 'idle' }
  | { phase: 'loading' }
  | { phase: 'done'; title: string; text: string }
  | { phase: 'fail'; text: string }

export default function SpatialReadout() {
  const [st, setSt] = useState<ReadoutState>({ phase: 'idle' })
  const hideTimer = useRef<number | null>(null)

  useEffect(() => {
    const onExplain = (e: Event) => {
      const d = (e as CustomEvent).detail || {}
      if (hideTimer.current) { window.clearTimeout(hideTimer.current); hideTimer.current = null }
      if (d.status === 'loading') { setSt({ phase: 'loading' }); return }
      if (d.status === 'fail') {
        setSt({ phase: 'fail', text: d.text || "I couldn't make that out — try holding it steadier in frame." })
        hideTimer.current = window.setTimeout(() => setSt({ phase: 'idle' }), 4200)
        return
      }
      if (d.status === 'done') {
        const text: string = (d.text || '').trim()
        setSt({ phase: 'done', title: d.title || '', text })
        // Auto-dismiss scales with length so there's time to read.
        const ms = Math.min(26000, 7000 + text.length * 45)
        hideTimer.current = window.setTimeout(() => setSt({ phase: 'idle' }), ms)
      }
    }
    window.addEventListener('corvus_explain', onExplain)
    return () => {
      window.removeEventListener('corvus_explain', onExplain)
      if (hideTimer.current) window.clearTimeout(hideTimer.current)
    }
  }, [])

  const visible = st.phase !== 'idle'

  return (
    <div style={{
      position: 'fixed', inset: 0, zIndex: 7, pointerEvents: 'none',
      display: 'flex', flexDirection: 'column', justifyContent: 'flex-end',
      alignItems: 'center', paddingBottom: '11%',
      opacity: visible ? 1 : 0,
      transition: 'opacity .5s ease',
    }}>
      {/* gentle floor gradient so text reads over any room */}
      <div style={{
        position: 'absolute', left: 0, right: 0, bottom: 0, height: '42%',
        background: 'linear-gradient(to top, rgba(4,5,8,0.72), rgba(4,5,8,0))',
        opacity: visible ? 1 : 0, transition: 'opacity .5s ease',
      }} />

      <div style={{
        position: 'relative', maxWidth: 760, padding: '0 6%', textAlign: 'center',
        transform: visible ? 'translateY(0)' : 'translateY(12px)',
        transition: 'transform .5s cubic-bezier(.2,.7,.2,1)',
      }}>
        {st.phase === 'loading' && <LookingShimmer />}

        {st.phase === 'done' && (
          <>
            {st.title && (
              <div style={{
                fontFamily: "'Share Tech Mono', ui-monospace, monospace",
                fontSize: 11, letterSpacing: 4, fontWeight: 400,
                color: 'rgba(232,200,144,0.85)', marginBottom: 14, textTransform: 'uppercase',
              }}>{clip(st.title, 64)}</div>
            )}
            <div style={{
              fontFamily: "-apple-system, 'Inter', 'Segoe UI', system-ui, sans-serif",
              fontSize: 21, lineHeight: 1.5, fontWeight: 420, letterSpacing: 0.2,
              color: 'rgba(245,245,247,0.96)',
              textShadow: '0 2px 24px rgba(0,0,0,0.6)',
              whiteSpace: 'pre-wrap',
            }}>{clip(st.text, 600)}</div>
          </>
        )}

        {st.phase === 'fail' && (
          <div style={{
            fontFamily: "-apple-system, 'Inter', system-ui, sans-serif",
            fontSize: 16, fontWeight: 420, color: 'rgba(232,200,144,0.85)',
            textShadow: '0 2px 18px rgba(0,0,0,0.6)',
          }}>{st.text}</div>
        )}
      </div>
    </div>
  )
}

function LookingShimmer() {
  // Show elapsed seconds + a gentle reassurance after ~6s so it never feels
  // broken during a slow first call (the vision model warms in the background).
  const [elapsed, setElapsed] = useState(0)
  useEffect(() => {
    const t0 = performance.now()
    const id = window.setInterval(() => setElapsed(Math.round((performance.now() - t0) / 1000)), 250)
    return () => window.clearInterval(id)
  }, [])
  const note = elapsed < 6 ? '' : elapsed < 30 ? 'thinking…' : 'warming the vision model (first call only)…'
  return (
    <div style={{
      fontFamily: "'Share Tech Mono', ui-monospace, monospace",
      fontSize: 13, letterSpacing: 6, color: 'rgba(232,200,144,0.75)',
      animation: 'novaPulse 1.3s ease-in-out infinite',
      display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 8,
    }}>
      <div>L O O K I N G{elapsed > 1 ? `   ${elapsed}s` : ''}</div>
      {note && (
        <div style={{ fontSize: 10, letterSpacing: 3, color: 'rgba(228,228,232,0.55)' }}>{note}</div>
      )}
      <style>{`@keyframes novaPulse{0%,100%{opacity:.35}50%{opacity:.9}}`}</style>
    </div>
  )
}

function clip(s: string, n: number): string {
  s = s.replace(/\s+/g, ' ').trim()
  return s.length > n ? s.slice(0, n - 1).trimEnd() + '…' : s
}
