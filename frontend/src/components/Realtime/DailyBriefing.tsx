// DailyBriefing — the Daily Command Center. When NOVA opens, a calm, premium
// briefing fades in: a greeting, what you did recently, fresh memories, and
// projects that have gone quiet. Auto-dismisses, or fades on first interaction.
// Restrained: dark glass, warm amber accents, generous whitespace. No clutter.

import { useEffect, useRef, useState } from 'react'

interface Briefing {
  greeting: string
  today: { text: string }[]
  recent: { title: string; day: string }[]
  stalled: { title: string; days: number }[]
  stats: { memories?: number; workflows?: number }
}

const MONO = "'Share Tech Mono', ui-monospace, monospace"
const SANS = "-apple-system, 'Inter', 'Segoe UI', system-ui, sans-serif"

export default function DailyBriefing() {
  const [b, setB] = useState<Briefing | null>(null)
  const [show, setShow] = useState(false)
  const dismissed = useRef(false)

  useEffect(() => {
    // Slight delay so it arrives AFTER the room/brain settles — feels intentional.
    const t = window.setTimeout(() => {
      fetch('/api/briefing').then(r => r.json()).then((d: Briefing) => {
        if (dismissed.current) return
        setB(d); setShow(true)
        // auto-fade after a calm reading window
        window.setTimeout(() => setShow(false), 16000)
      }).catch(() => {})
    }, 1400)
    const dismiss = () => { dismissed.current = true; setShow(false) }
    // fade on first real interaction so it never blocks the experience
    window.addEventListener('pointerdown', dismiss, { once: true })
    return () => {
      window.clearTimeout(t)
      window.removeEventListener('pointerdown', dismiss)
    }
  }, [])

  if (!b) return null

  return (
    <div style={{
      position: 'fixed', top: 0, left: 0, height: '100vh', width: 360,
      zIndex: 6, pointerEvents: 'none',
      padding: '90px 0 0 44px',
      opacity: show ? 1 : 0,
      transform: show ? 'translateX(0)' : 'translateX(-16px)',
      transition: 'opacity .7s ease, transform .7s cubic-bezier(.2,.8,.2,1)',
    }}>
      {/* greeting */}
      <div style={{
        fontFamily: SANS, fontSize: 22, fontWeight: 500, letterSpacing: 0.2,
        color: 'rgba(245,245,247,0.96)', marginBottom: 4,
        textShadow: '0 2px 20px rgba(0,0,0,0.6)',
      }}>{b.greeting}</div>
      <div style={{
        fontFamily: MONO, fontSize: 9.5, letterSpacing: 3, textTransform: 'uppercase',
        color: 'rgba(232,200,144,0.7)', marginBottom: 26,
      }}>
        {b.stats?.memories ? `${b.stats.memories} memories` : ''}{b.stats?.workflows ? ` · ${b.stats.workflows} workflows` : ''}
      </div>

      {b.today && b.today.length > 0 && (
        <Section label="RECENTLY">
          {b.today.slice(0, 3).map((t, i) => (
            <Row key={i} text={t.text} />
          ))}
        </Section>
      )}

      {b.recent && b.recent.length > 0 && (
        <Section label="FRESH MEMORIES">
          {b.recent.slice(0, 4).map((m, i) => (
            <Row key={i} text={m.title} tail={m.day} />
          ))}
        </Section>
      )}

      {b.stalled && b.stalled.length > 0 && (
        <Section label="GONE QUIET">
          {b.stalled.slice(0, 3).map((s, i) => (
            <Row key={i} text={s.title} tail={`${s.days}d`} muted />
          ))}
        </Section>
      )}
    </div>
  )
}

function Section({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div style={{ marginBottom: 22 }}>
      <div style={{
        fontFamily: MONO, fontSize: 9, letterSpacing: 3, textTransform: 'uppercase',
        color: 'rgba(225,225,228,0.40)', marginBottom: 9,
      }}>{label}</div>
      <div style={{ display: 'flex', flexDirection: 'column', gap: 7 }}>{children}</div>
    </div>
  )
}

function Row({ text, tail, muted }: { text: string; tail?: string; muted?: boolean }) {
  return (
    <div style={{
      display: 'flex', justifyContent: 'space-between', alignItems: 'baseline', gap: 12,
      fontFamily: SANS, fontSize: 13, fontWeight: 420, lineHeight: 1.35,
      color: muted ? 'rgba(228,228,232,0.5)' : 'rgba(232,232,236,0.9)',
      textShadow: '0 1px 14px rgba(0,0,0,0.5)',
    }}>
      <span style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>{text}</span>
      {tail && <span style={{ fontFamily: MONO, fontSize: 9, color: 'rgba(232,200,144,0.6)', flexShrink: 0 }}>{tail}</span>}
    </div>
  )
}
