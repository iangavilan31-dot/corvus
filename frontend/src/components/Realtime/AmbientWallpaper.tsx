// AmbientWallpaper — CORVUS as a living desktop, 24/7.
//
// After IDLE_MS without any input (mouse, keys, voice, hands), the room
// exhales: UI chrome recedes, the brain summons itself center-stage and
// rotates glacially, a cinematic clock fades up, and WHISPERS of the user's
// real memories drift past one at a time — your own life as the wallpaper.
// Any interaction wakes it instantly (chrome returns in 600ms).
//
// Dev: press W to toggle wallpaper mode immediately.
import { useEffect, useRef, useState } from 'react'
import { getMemories, summonAmbientBrain, stillAmbientBrain } from './SpatialObjects'

const IDLE_MS = 90_000          // stillness before the wallpaper breathes in
const WHISPER_EVERY = 14_000    // one memory whisper at a time
const EASE = 'cubic-bezier(.22,1,.36,1)'
const MONO = "'Share Tech Mono', ui-monospace, monospace"
const LABEL = "'Rajdhani', -apple-system, 'Segoe UI', system-ui, sans-serif"

// Elegant anchor slots for whispers — asymmetric, editorial, never centered
// on the brain. [xvw, yvh, align]
const SLOTS: [number, number, 'left' | 'right'][] = [
  [12, 26, 'left'], [70, 22, 'left'], [14, 66, 'left'],
  [68, 64, 'left'], [40, 16, 'left'], [58, 78, 'left'],
]

interface Whisper { key: number; label: string; day?: string; slot: number }

// Imported notes carry machine names ("ChatGPT__Topic__a3d02c35") — whispers
// must read like thoughts, not filenames.
function humanizeTitle(raw: string): string {
  return raw
    .replace(/^(ChatGPT|Claude)__/i, '')
    .replace(/__[0-9a-f]{6,}$/i, '')
    .replace(/[_-]+/g, ' ')
    .trim()
}

function Clock() {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const t = setInterval(() => setNow(new Date()), 1000)
    return () => clearInterval(t)
  }, [])
  const hh = now.getHours().toString().padStart(2, '0')
  const mm = now.getMinutes().toString().padStart(2, '0')
  const date = now.toLocaleDateString('en-US', {
    weekday: 'long', month: 'long', day: 'numeric',
  })
  // Reference aesthetic (corvus-phase-idle): the clock is an INSTRUMENT in
  // the corner, not a billboard. Small, tracked, bottom-right.
  return (
    <div style={{
      position: 'fixed', right: 44, bottom: 34,
      textAlign: 'right', pointerEvents: 'none',
    }}>
      <div style={{
        fontFamily: MONO, fontWeight: 400, fontSize: 15,
        letterSpacing: '0.3em', color: 'rgba(190,214,228,0.62)',
        fontVariantNumeric: 'tabular-nums',
        textShadow: '0 0 18px rgba(110,180,220,0.25)',
      }}>
        {hh}:{mm}
      </div>
      <div style={{
        marginTop: 5, fontFamily: MONO, fontSize: 8, letterSpacing: '0.4em',
        textTransform: 'uppercase', color: 'rgba(170,196,212,0.32)',
      }}>{date}</div>
    </div>
  )
}

export default function AmbientWallpaper() {
  const [active, setActive] = useState(false)
  const [whisper, setWhisper] = useState<Whisper | null>(null)
  const forced = useRef(false)
  const idleTimer = useRef<number>()
  const whisperTimer = useRef<number>()
  const whisperKey = useRef(0)
  const activeRef = useRef(false)
  activeRef.current = active

  // ── Idle detection ─────────────────────────────────────────────────────────
  useEffect(() => {
    const arm = () => {
      window.clearTimeout(idleTimer.current)
      idleTimer.current = window.setTimeout(() => setActive(true), IDLE_MS)
    }
    const wake = (e?: Event) => {
      // The W toggle itself must not count as a wake
      if (e && e.type === 'keydown' && (e as KeyboardEvent).key.toLowerCase() === 'w') return
      if (forced.current) return           // explicitly held open — only W releases
      if (activeRef.current) setActive(false)
      arm()
    }
    const onKey = (e: KeyboardEvent) => {
      const tag = (e.target as HTMLElement)?.tagName
      if (tag === 'INPUT' || tag === 'TEXTAREA') return
      if (e.key.toLowerCase() === 'w') {
        forced.current = !activeRef.current
        setActive(v => !v)
        arm()
      }
    }
    arm()
    window.addEventListener('pointermove', wake)
    window.addEventListener('pointerdown', wake)
    window.addEventListener('keydown', wake)
    window.addEventListener('keydown', onKey)
    window.addEventListener('corvus_ws', wake)      // voice/backend traffic wakes too
    return () => {
      window.clearTimeout(idleTimer.current)
      window.removeEventListener('pointermove', wake)
      window.removeEventListener('pointerdown', wake)
      window.removeEventListener('keydown', wake)
      window.removeEventListener('keydown', onKey)
      window.removeEventListener('corvus_ws', wake)
    }
  }, [])

  // ── Choreography on enter/exit ─────────────────────────────────────────────
  useEffect(() => {
    if (active) {
      summonAmbientBrain()
      const next = () => {
        const mems = getMemories()
        if (mems.length) {
          const m = mems[Math.floor(Math.random() * mems.length)]
          const label = humanizeTitle(m.label)
          if (label.length >= 3) {
            setWhisper({
              key: ++whisperKey.current,
              label,
              slot: whisperKey.current % SLOTS.length,
            })
          }
        }
        whisperTimer.current = window.setTimeout(next, WHISPER_EVERY)
      }
      whisperTimer.current = window.setTimeout(next, 3500)
    } else {
      stillAmbientBrain()
      setWhisper(null)
      window.clearTimeout(whisperTimer.current)
    }
    return () => window.clearTimeout(whisperTimer.current)
  }, [active])

  // Chrome recede: dim every fixed UI layer except ourselves + the 3D scene.
  // Done via a body class so components don't need to know about us.
  useEffect(() => {
    const s = document.createElement('style')
    s.textContent = `
      body.nova-wallpaper .nova-chrome { opacity: 0 !important; transition: opacity 1.4s ${EASE}; }
    `
    document.head.appendChild(s)
    return () => s.remove()
  }, [])
  useEffect(() => {
    document.body.classList.toggle('nova-wallpaper', active)
    return () => document.body.classList.remove('nova-wallpaper')
  }, [active])

  const slot = whisper ? SLOTS[whisper.slot] : null
  return (
    <div aria-hidden style={{
      position: 'fixed', inset: 0, zIndex: 4, pointerEvents: 'none',
      opacity: active ? 1 : 0,
      transition: `opacity ${active ? 2.2 : 0.55}s ${EASE}`,
    }}>
      {/* Deepen the room edges very slightly — cinema, not a dimmer */}
      <div style={{
        position: 'absolute', inset: 0,
        background: 'radial-gradient(ellipse at 50% 42%, transparent 46%, rgba(1,3,7,0.55) 100%)',
      }} />

      {active && <Clock />}

      {/* One memory whisper at a time — a thought surfacing */}
      {active && whisper && slot && (
        <div key={whisper.key} style={{
          position: 'fixed', left: `${slot[0]}vw`, top: `${slot[1]}vh`,
          maxWidth: 340, animation: `novaWhisper ${WHISPER_EVERY - 800}ms ${EASE} both`,
        }}>
          <style>{`@keyframes novaWhisper{
            0%   { opacity: 0; transform: translateY(10px); filter: blur(6px); }
            9%   { opacity: 1; transform: translateY(0);    filter: blur(0); }
            82%  { opacity: 1; }
            100% { opacity: 0; transform: translateY(-8px); filter: blur(4px); }
          }`}</style>
          <div style={{
            display: 'flex', alignItems: 'baseline', gap: 9,
          }}>
            <span style={{
              width: 5, height: 5, borderRadius: '50%', flexShrink: 0,
              background: 'rgba(232,200,144,0.9)',
              boxShadow: '0 0 12px rgba(232,200,144,0.5)',
              transform: 'translateY(-2px)',
            }} />
            <div>
              <div style={{
                fontFamily: LABEL, fontWeight: 500, fontSize: 15,
                color: 'rgba(230,236,242,0.82)', lineHeight: 1.35,
                textShadow: '0 1px 18px rgba(0,0,0,0.7)',
              }}>{whisper.label}</div>
              <div style={{
                marginTop: 4, fontFamily: MONO, fontSize: 8, letterSpacing: '0.34em',
                textTransform: 'uppercase', color: 'rgba(200,214,226,0.42)',
              }}>REMEMBERED</div>
            </div>
          </div>
        </div>
      )}

      {/* Corner instrumentation — matches the reference idle frame */}
      {active && (
        <>
          <div style={{
            position: 'fixed', left: 44, bottom: 34,
            fontFamily: MONO, fontSize: 9, letterSpacing: '0.5em',
            color: 'rgba(170,196,212,0.38)',
            display: 'flex', alignItems: 'center', gap: 10,
          }}>
            <span style={{
              width: 4, height: 4, borderRadius: '50%',
              background: 'rgba(120,200,240,0.65)',
              animation: 'novaBreath 4.5s ease-in-out infinite',
            }} />
            <style>{'@keyframes novaBreath{0%,100%{opacity:.4}50%{opacity:1}}'}</style>
            AVAILABLE
          </div>
          <div style={{
            position: 'fixed', left: 44, top: 30,
            fontFamily: MONO, fontSize: 9, letterSpacing: '0.5em',
            color: 'rgba(170,196,212,0.30)',
          }}>01&nbsp;&nbsp;&nbsp;IDLE</div>
        </>
      )}
    </div>
  )
}
