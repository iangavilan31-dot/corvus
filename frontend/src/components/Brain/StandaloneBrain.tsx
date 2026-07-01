import { useEffect, useRef, useState } from 'react'
import LiveTranscript from '../Realtime/LiveTranscript'
import EnvVoice from '../Realtime/EnvVoice'
import SpatialReadout from '../Realtime/SpatialReadout'
import DailyBriefing from '../Realtime/DailyBriefing'
import HandDiagnostics from '../Realtime/HandDiagnostics'
import CommandHelp from '../Realtime/CommandHelp'
import DarkOrb from '../Realtime/DarkOrb'
import AmbientWallpaper from '../Realtime/AmbientWallpaper'
import { ensureHands, stopHands, getHandStream, getHand, getHandB, getSkeleton, HAND_BONES } from '../Realtime/handTracker'
import type { Pt } from '../Realtime/handTracker'
import { spatial } from '../Realtime/spatialState'
import SpatialPanels from '../Realtime/SpatialPanels'

// Soft fingertip / pinch indicator that lives where the hand is, plus a
// contextual hint that appears ONLY when relevant (hovering / holding).
// Mutates DOM directly each frame — no React re-renders.
// Full 21-landmark hand skeleton for BOTH hands, drawn on a canvas and
// aligned to the dimmed webcam (object-fit: cover, mirrored). Reads as
// CORVUS perceiving your actual hands — bones + joints + a pinch ring.
function HandCursor() {
  const cv = useRef<HTMLCanvasElement>(null)
  useEffect(() => {
    let raf = 0
    const canvas = cv.current!
    const ctx = canvas.getContext('2d')!
    const resize = () => { canvas.width = window.innerWidth; canvas.height = window.innerHeight }
    resize()
    window.addEventListener('resize', resize)

    // Match the webcam <video> object-fit:cover mapping (source ≈ 4:3).
    const mapPt = (p: Pt): [number, number] => {
      const vw = canvas.width, vh = canvas.height, ar = 4 / 3
      let dispW: number, dispH: number, ox: number, oy: number
      if (vw / vh > ar) { dispW = vw; dispH = vw / ar; ox = 0; oy = (vh - dispH) / 2 }
      else { dispH = vh; dispW = vh * ar; oy = 0; ox = (vw - dispW) / 2 }
      return [ox + p.x * dispW, oy + p.y * dispH]
    }

    const TIPS = new Set([4, 8, 12, 16, 20])
    // `conf` (0..1 tracking confidence) fades the whole hand calmly so a
    // momentary tracking dip reads as a gentle fade, never a spasm. `grip`
    // (0..1 CONFIRMED pinch) drives the ring so you always see when CORVUS
    // has actually registered a grab.
    const drawHand = (s: Pt[], rgb: string, accent: string, conf: number, grip: number) => {
      const a0 = Math.max(0, Math.min(1, conf))         // global alpha = confidence
      // bones — flat strokes, NO shadow (shadowBlur on canvas is GPU-heavy)
      ctx.shadowBlur = 0
      ctx.lineWidth = 2
      ctx.strokeStyle = `rgba(${rgb},${(0.6 * a0).toFixed(3)})`
      ctx.beginPath()
      for (const [a, b] of HAND_BONES) {
        const [ax, ay] = mapPt(s[a]); const [bx, by] = mapPt(s[b])
        ctx.moveTo(ax, ay); ctx.lineTo(bx, by)
      }
      ctx.stroke()
      // joints — single batched draw, no shadow
      for (let i = 0; i < 21; i++) {
        const [x, y] = mapPt(s[i])
        const tip = TIPS.has(i)
        ctx.beginPath()
        ctx.fillStyle = tip
          ? accent.replace(/[\d.]+\)$/, `${(0.95 * a0).toFixed(3)})`)
          : `rgba(${rgb},${(0.85 * a0).toFixed(3)})`
        ctx.arc(x, y, tip ? 4.5 : 2.6, 0, Math.PI * 2)
        ctx.fill()
      }
      // pinch ring at thumb(4)↔index(8) midpoint — radius tracks the analog
      // pinch; STYLE snaps to confirmed grip so the state is unambiguous.
      const [tx, ty] = mapPt(s[4]); const [ix, iy] = mapPt(s[8])
      const mx = (tx + ix) / 2, my = (ty + iy) / 2
      const gap = Math.hypot(tx - ix, ty - iy)
      const pinch = Math.max(0, Math.min(1, 1 - (gap - 22) / 90))
      const r = 26 - pinch * 16
      if (grip > 0.5) {
        // CONFIRMED grip: solid amber filled disc + ring — reads as "locked".
        ctx.fillStyle = `rgba(232,176,104,${(0.20 * a0).toFixed(3)})`
        ctx.beginPath(); ctx.arc(mx, my, r, 0, Math.PI * 2); ctx.fill()
        ctx.lineWidth = 2.2
        ctx.strokeStyle = `rgba(240,196,128,${(0.95 * a0).toFixed(3)})`
      } else {
        ctx.lineWidth = 1.5
        ctx.strokeStyle = `rgba(${rgb},${(0.78 * a0).toFixed(3)})`
      }
      ctx.beginPath()
      ctx.arc(mx, my, r, 0, Math.PI * 2)
      ctx.stroke()
      return { mx, my }
    }

    // Throttle to ~30fps (browser STT, hand tracker, three.js, observer all
    // share the GPU/CPU). 30Hz cursor redraw is imperceptibly different from
    // 60Hz but halves the cost.
    let lastDraw = 0
    let wasEmpty = true                              // last frame had no hands?
    const tick = (now: number) => {
      raf = requestAnimationFrame(tick)
      if (now - lastDraw < 33) return
      lastDraw = now
      const { a, b } = getSkeleton()
      const empty = !a && !b
      // If nothing to draw and the canvas is already empty, skip entirely.
      if (empty && wasEmpty) return
      ctx.clearRect(0, 0, canvas.width, canvas.height)
      if (empty) { wasEmpty = true; return }
      wasEmpty = false
      const hA = getHand(); const hB = getHandB()
      let anchor: { mx: number; my: number } | null = null
      // Confidence floors at 0.35 so a tracked-but-uncertain hand is still
      // clearly visible (never fully disappears mid-use) — graceful, calm.
      if (a) anchor = drawHand(a, '210,210,214', 'rgba(245,245,247,0.95)', Math.max(0.35, hA.confidence), hA.grip)
      if (b) drawHand(b, '232,176,104', 'rgba(244,224,176,0.95)', Math.max(0.35, hB.confidence), hB.grip)
      const h = hA
      const msg = spatial.grabbed ? 'RELEASE TO DROP'
        : spatial.hovering ? 'PINCH TO HOLD' : ''
      if (msg && (anchor || h.present > 0.4)) {
        const px = anchor ? anchor.mx + 30 : (h.x * 0.5 + 0.5) * canvas.width + 30
        const py = anchor ? anchor.my : (0.5 - h.y * 0.5) * canvas.height
        ctx.font = "10px 'Share Tech Mono', monospace"
        ctx.fillStyle = 'rgba(232,232,236,0.85)'
        ctx.fillText(msg, px, py)
      }
    }
    raf = requestAnimationFrame(tick)
    return () => { cancelAnimationFrame(raf); window.removeEventListener('resize', resize) }
  }, [])
  return (
    <canvas ref={cv} style={{
      position: 'fixed', inset: 0, zIndex: 6, pointerEvents: 'none',
    }} />
  )
}

// Dimmed, desaturated live-camera environment. CORVUS inhabits the user's
// real space — the intelligence is present before interaction. Reuses the
// hand-tracker's stream so the camera is only opened once. Optional: only
// shown when the user enables CAM.
function WebcamBackdrop() {
  const ref = useRef<HTMLVideoElement>(null)
  useEffect(() => {
    let raf = 0
    const attach = () => {
      const s = getHandStream()
      if (s && ref.current && ref.current.srcObject !== s) {
        ref.current.srcObject = s
        ref.current.play().catch(() => {})
      }
      if (!s) raf = window.setTimeout(attach, 250)
    }
    attach()
    return () => window.clearTimeout(raf)
  }, [])
  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 0, pointerEvents: 'none', overflow: 'hidden' }}>
      <video
        ref={ref}
        autoPlay muted playsInline
        style={{
          width: '100%', height: '100%', objectFit: 'cover',
          transform: 'scaleX(-1)',                       // mirror = natural
          // Late-night-hacker-room cinematic grade: visible, premium,
          // not pitch-black, not washed out.
          filter: 'grayscale(0.35) brightness(0.78) contrast(1.18) saturate(0.85) blur(0.4px)',
          opacity: 0.92,
        }}
      />
      {/* Cinematic vignette so the room sinks into darkness at the edges. */}
      <div style={{
        position: 'absolute', inset: 0,
        background:
          'radial-gradient(ellipse at 50% 44%, rgba(2,5,11,0) 0%, rgba(2,5,11,0.18) 50%, rgba(2,5,11,0.78) 100%)',
      }} />
    </div>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// CORVUS — Phase 1: chrome, typography, spacing, atmosphere, waveform position.
// No orb / shroud yet (Phase 2-3). Restrained industrial-HUD aesthetic.
// ─────────────────────────────────────────────────────────────────────────────

type CorvusState = 'idle' | 'bloom' | 'brain'

// Restrained palette — desaturated, low brightness, sparse accent.
const C = {
  bg:      '#02050B',
  dim:     'rgba(176,205,228,0.42)',
  mid:     'rgba(196,219,238,0.68)',
  bright:  'rgba(214,234,250,0.92)',
  accent:  '#6FB8E8',
  hair:    'rgba(150,190,220,0.10)',
  hairLit: 'rgba(150,190,220,0.22)',
}
const MONO = "'Share Tech Mono', ui-monospace, monospace"

function useFullscreenReset() {
  useEffect(() => {
    const s = document.createElement('style')
    s.textContent = `
      html,body,#root{margin:0;padding:0;width:100%;height:100%;overflow:hidden;
        background:${C.bg};color-scheme:dark}
      body{overscroll-behavior:none}::-webkit-scrollbar{display:none}
      *{-webkit-font-smoothing:antialiased;-moz-osx-font-smoothing:grayscale}
    `
    document.head.appendChild(s)
    return () => { s.remove() }
  }, [])
}

// ── Tiny thin-line glyphs (kept minimal + low opacity) ───────────────────────

const Glyph = {
  home: (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke={C.mid} strokeWidth="1.4">
      <path d="M3 11l9-7 9 7" /><path d="M6 10v9h12v-9" />
    </svg>
  ),
  cloud: (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke={C.dim} strokeWidth="1.3">
      <path d="M7 18h10a4 4 0 0 0 .5-7.97A6 6 0 0 0 6 9a4 4 0 0 0 1 9z" />
    </svg>
  ),
  mic: (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke={C.dim} strokeWidth="1.3">
      <rect x="9" y="3" width="6" height="11" rx="3" /><path d="M6 11a6 6 0 0 0 12 0M12 17v4" />
    </svg>
  ),
  dot: (
    <svg width="12" height="12" viewBox="0 0 12 12"><circle cx="6" cy="6" r="2.4" fill={C.accent} /></svg>
  ),
  wave: (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke={C.dim} strokeWidth="1.4">
      <path d="M2 12h3l2-5 3 10 3-12 3 9 2-2h4" />
    </svg>
  ),
  task: (
    <svg width="13" height="13" viewBox="0 0 24 24" fill="none" stroke={C.dim} strokeWidth="1.3">
      <path d="M12 3v18M3 12h18M6 6l12 12M18 6L6 18" />
    </svg>
  ),
  bolt: (
    <svg width="12" height="13" viewBox="0 0 24 24" fill="none" stroke={C.dim} strokeWidth="1.3">
      <path d="M13 2L5 14h6l-2 8 8-12h-6z" />
    </svg>
  ),
}

export default function StandaloneBrain() {
  useFullscreenReset()
  const rootRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    ensureHands()
    return () => { stopHands() }
  }, [])

  // Auto-fullscreen. Browsers ONLY allow requestFullscreen from a real
  // user-activation gesture — a CLICK, KEYPRESS, or TOUCH. (mousemove/wheel
  // do NOT count, which is why moving the mouse never worked.) So:
  //   - Any click / keypress while not fullscreen → enter it.
  //   - Intent is per-session in memory (NOT sticky localStorage), so a
  //     refresh always wants fullscreen again; Esc only stops it until reload.
  //   - Voice "fullscreen" arms it; the next click fulfills.
  //   - Press F any time to toggle.
  const [showFsHint, setShowFsHint] = useState(true)
  useEffect(() => {
    let wantFull = true           // session intent — reset every load
    let wasFull = false

    const goFull = () => {
      try {
        const el = document.documentElement
        if (!document.fullscreenElement && el.requestFullscreen) {
          el.requestFullscreen({ navigationUI: 'hide' } as FullscreenOptions).catch(() => {})
        }
      } catch { /* ignore */ }
    }
    const exitFull = () => { try { document.exitFullscreen?.() } catch { /* */ } }

    // CLICK / KEY = valid activation. Enter fullscreen if we still want it.
    const onActivate = (e: Event) => {
      // 'F' toggles explicitly
      if (e.type === 'keydown' && (e as KeyboardEvent).key.toLowerCase() === 'f') {
        if (document.fullscreenElement) { exitFull() } else { wantFull = true; goFull() }
        setShowFsHint(false); return
      }
      if (wantFull && !document.fullscreenElement) goFull()
      setShowFsHint(false)
    }
    window.addEventListener('pointerdown', onActivate)
    window.addEventListener('keydown', onActivate)
    window.addEventListener('touchstart', onActivate)

    const onChange = () => {
      const isFull = !!document.fullscreenElement
      if (wasFull && !isFull) wantFull = false   // user exited → stop for this session
      wasFull = isFull
      setShowFsHint(!isFull)
    }
    document.addEventListener('fullscreenchange', onChange)

    // Voice "fullscreen": arm intent; the immediate try may be blocked (no
    // activation), but the next click will fulfill it.
    const onVoice = () => { wantFull = true; goFull() }
    window.addEventListener('corvus_fullscreen', onVoice)

    return () => {
      window.removeEventListener('pointerdown', onActivate)
      window.removeEventListener('keydown', onActivate)
      window.removeEventListener('touchstart', onActivate)
      window.removeEventListener('corvus_fullscreen', onVoice)
      document.removeEventListener('fullscreenchange', onChange)
    }
  }, [])

  // Hide cursor after inactivity — kills the localhost/browser feeling.
  useEffect(() => {
    if (!rootRef.current) return
    let t: number | undefined
    const reveal = () => {
      document.body.style.cursor = 'default'
      window.clearTimeout(t)
      t = window.setTimeout(() => { document.body.style.cursor = 'none' }, 2200)
    }
    reveal()
    window.addEventListener('pointermove', reveal)
    window.addEventListener('keydown', reveal)
    return () => {
      window.removeEventListener('pointermove', reveal)
      window.removeEventListener('keydown', reveal)
      window.clearTimeout(t); document.body.style.cursor = 'default'
    }
  }, [])

  useEffect(() => {
    const ws = new WebSocket(`ws://${window.location.hostname}:8000/ws`)
    ws.onmessage = (e) => {
      try {
        const m = JSON.parse(e.data)
        window.dispatchEvent(new CustomEvent('corvus_ws', { detail: m }))
      } catch { /* ignore */ }
    }
    const send = (e: Event) => {
      const d = (e as CustomEvent).detail
      if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify(d))
    }
    window.addEventListener('corvus_send', send)
    return () => { window.removeEventListener('corvus_send', send); ws.close() }
  }, [])

  return (
    <div ref={rootRef} style={{
      position: 'fixed', inset: 0, width: '100vw', height: '100vh',
      background: C.bg, overflow: 'hidden', userSelect: 'none',
      fontFamily: "-apple-system, 'Inter', 'Segoe UI', system-ui, sans-serif",
    }}>
      <WebcamBackdrop />
      <SpatialPanels />
      <HandCursor />

      {/* ── Cognition field + 3D spatial scene ──
          pointerEvents ON so brain nodes are hoverable (title labels).
          Panels/HUD live at higher z-index and still receive events first. */}
      <div style={{ position: 'fixed', inset: 0, zIndex: 1, pointerEvents: 'auto' }}>
        <DarkOrb base={0.28} cam={true} />
      </div>

      {/* ── Environmental voice feedback — replaces the waveform bar ── */}
      <EnvVoice />

      {/* Chrome layer — recedes when NOVA becomes a living wallpaper (idle) */}
      <div className="nova-chrome">
        {/* ── Daily Command Center — calm briefing on open ── */}
        <DailyBriefing />

        {/* ── Dev diagnostics (toggle D) — live tracking signals for tuning ── */}
        <HandDiagnostics />

        {/* ── Command cheatsheet (toggle H) — discoverable voice + gesture map ── */}
        <CommandHelp />

        {/* ── The ONLY persistent chrome: tiny CORVUS mark + a status dot ── */}
        <div style={{ position: 'fixed', top: 28, left: 40, zIndex: 5,
          fontFamily: MONO, fontSize: 10, letterSpacing: 5, fontWeight: 400,
          color: 'rgba(225,225,228,0.42)', display: 'flex', alignItems: 'center', gap: 10 }}>
          <span style={{ width: 5, height: 5, borderRadius: '50%',
            background: 'rgba(220,220,224,0.55)' }} />
          NOVA
        </div>

        {/* One-time immersive hint — disappears the moment you click/press F. */}
        {showFsHint && (
          <div style={{
            position: 'fixed', bottom: 30, left: '50%', transform: 'translateX(-50%)',
            zIndex: 5, fontFamily: MONO, fontSize: 10, letterSpacing: 3,
            color: 'rgba(225,225,228,0.40)', pointerEvents: 'none',
            transition: 'opacity .3s ease',
          }}>
            CLICK ANYWHERE · OR PRESS F · FOR IMMERSIVE
          </div>
        )}
      </div>

      {/* ── Ambient "Explain Reality" readout — NOVA narrates what it sees ── */}
      <SpatialReadout />

      {/* ── Transient speech subtitle — appears as you speak ── */}
      <LiveTranscript />

      {/* ── Living wallpaper — CORVUS as the resting state of the desktop ── */}
      <AmbientWallpaper />
    </div>
  )
}
