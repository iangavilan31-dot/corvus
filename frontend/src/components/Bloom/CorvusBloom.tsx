import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { LivingIdle, LivingBloom, LivingBrain, LivingLayerStyles } from './LivingLayers'

// ── Types ────────────────────────────────────────────────────────────────────

interface RealNode {
  id: string
  label: string
  type: string
  weight: number
  x: number
  y: number
  z: number
  modified_ts?: number
}

type BloomState = 'idle' | 'bloom' | 'brain'

// Asset paths. We try video first (idlefull.mp4 / bloomfull.mp4 /
// brainfull.mp4) for living motion; fall back to .png if the video file
// isn't present. Drop your generated loops into `frontend/public/corvus/`.
const BG_IMAGES: Record<BloomState, string> = {
  idle:  '/corvus/idlefull.png',
  bloom: '/corvus/bloomfull.png',
  brain: '/corvus/brainfull.png',
}
const BG_VIDEOS: Record<BloomState, string> = {
  idle:  '/corvus/idlefull.mp4',
  bloom: '/corvus/bloomfull.mp4',
  brain: '/corvus/brainfull.mp4',
}

// ── MediaPlate — fullscreen video (preferred) with image fallback ────────────
//
// Tries the .mp4 loop first. If the video file 404s, falls back to .png.
// Once any one state's video errors, every state falls back to its .png so
// the experience stays consistent across mode changes.

function MediaPlate({
  state, active, fallback, onVideoFail,
}: {
  state: BloomState
  active: boolean
  fallback: boolean
  onVideoFail: () => void
}) {
  const sharedStyle: React.CSSProperties = {
    position: 'fixed', inset: 0,
    width: '100vw', height: '100vh',
    objectFit: 'cover',
    objectPosition: 'center',
    pointerEvents: 'none',
    opacity: active ? 1 : 0,
    transition: 'opacity 0.9s cubic-bezier(0.4, 0, 0.2, 1)',
  }

  if (!fallback) {
    return (
      <video
        src={BG_VIDEOS[state]}
        autoPlay
        muted
        loop
        playsInline
        preload="auto"
        onError={onVideoFail}
        style={sharedStyle}
      />
    )
  }
  return (
    <img
      src={BG_IMAGES[state]}
      alt=""
      draggable={false}
      style={sharedStyle}
      onError={(e) => {
        (e.currentTarget as HTMLImageElement).style.display = 'none'
      }}
    />
  )
}

// ── WebcamFeed — small picture-in-picture self-view ─────────────────────────
//
// When toggled on, requests `getUserMedia({ video })`, mirrors the stream
// (selfie-style), and renders it as a subtle PiP near the bottom-right.
// Stream is stopped cleanly when toggled off or the component unmounts.

function WebcamFeed({ enabled }: { enabled: boolean }) {
  const videoRef = useRef<HTMLVideoElement>(null)

  useEffect(() => {
    if (!enabled) return
    let stream: MediaStream | null = null
    let cancelled = false
    navigator.mediaDevices
      ?.getUserMedia({ video: { width: 480, height: 360 }, audio: false })
      .then(s => {
        if (cancelled) { s.getTracks().forEach(t => t.stop()); return }
        stream = s
        if (videoRef.current) videoRef.current.srcObject = s
      })
      .catch(err => {
        console.warn('[CORVUS Bloom] Webcam access denied:', err)
      })
    return () => {
      cancelled = true
      stream?.getTracks().forEach(t => t.stop())
    }
  }, [enabled])

  if (!enabled) return null
  return (
    <video
      ref={videoRef}
      autoPlay muted playsInline
      style={{
        position: 'fixed',
        bottom: 100, right: 32,
        width: 220, height: 165,
        objectFit: 'cover',
        border: '1px solid rgba(207,233,255,0.2)',
        boxShadow: '0 0 24px rgba(0,0,0,0.6), 0 0 60px rgba(60,160,230,0.18)',
        zIndex: 7,
        opacity: 0.85,
        transform: 'scaleX(-1)',  // selfie mirror
      }}
    />
  )
}

// ── Deep starfield — sparse twinkling stars across the FULL viewport.
// Lives in the outer monitor space around the contained focal image so the
// periphery feels like extended dimensional space, not blank canvas.
// Static positions, brightness-only animation, near-zero cost.

function DeepStarField() {
  const stars = useMemo(() => {
    const N = 45
    return Array.from({ length: N }, (_, i) => {
      // Deterministic positions via hash so layout is stable across renders
      const seed = i * 9301 + 49297
      const rx = ((seed * 233) % 10000) / 10000
      const ry = ((seed * 491) % 10000) / 10000
      return {
        id: i,
        x: rx * 100,
        y: ry * 100,
        size: 0.5 + ((i * 17) % 12) / 10,
        delay: (i * 0.31) % 6,
        duration: 4 + ((i * 7) % 5),
        warm: i % 23 === 0,
      }
    })
  }, [])

  return (
    <div style={{ position: 'fixed', inset: 0, pointerEvents: 'none', zIndex: 2 }}>
      {stars.map(s => (
        <div
          key={s.id}
          style={{
            position: 'absolute',
            left: `${s.x}%`, top: `${s.y}%`,
            width: s.size, height: s.size,
            borderRadius: '50%',
            background: s.warm ? '#FFD7A0' : '#CFE9FF',
            boxShadow: `0 0 ${s.size * 3}px ${s.warm ? 'rgba(255,200,140,0.4)' : 'rgba(140,200,255,0.4)'}`,
            opacity: 0,
            animation: `corvus-twinkle ${s.duration}s ease-in-out ${s.delay}s infinite`,
          }}
        />
      ))}
    </div>
  )
}

// ── Pulsing neural-firing markers (BRAIN only) — 10 small dots that flash at
// different rhythms across the screen, layered on top of the static image so
// the field reads as alive. Pure CSS keyframes, near-zero cost.

function NeuralPulses() {
  const pulses = useMemo(() => Array.from({ length: 10 }, (_, i) => ({
    id: i,
    x: 12 + ((i * 137.5) % 76),
    y: 18 + ((i * 87.3) % 62),
    size: 3 + (i % 4) * 1.5,
    delay: (i * 0.7) % 4,
    duration: 2.5 + (i % 3) * 0.8,
    warm: i === 2 || i === 7,
  })), [])

  return (
    <div style={{ position: 'fixed', inset: 0, pointerEvents: 'none', zIndex: 2, mixBlendMode: 'screen' }}>
      {pulses.map(p => (
        <div
          key={p.id}
          style={{
            position: 'absolute',
            left: `${p.x}%`, top: `${p.y}%`,
            width: p.size, height: p.size,
            borderRadius: '50%',
            background: p.warm ? '#FFB070' : '#9FE0FF',
            boxShadow: `0 0 ${p.size * 4}px ${p.warm ? '#FFB070' : '#5CC0FF'}`,
            animation: `corvus-pulse ${p.duration}s ease-in-out ${p.delay}s infinite`,
            opacity: 0,
            willChange: 'opacity, transform',
          }}
        />
      ))}
    </div>
  )
}

// ── Slow light-sweep shimmer for BRAIN — diagonal gradient that travels across
// the screen at ~8s/cycle. Adds the illusion of a signal pulse moving through
// the neural net. Single div, single keyframe — zero GPU cost.

function LineShimmer() {
  return (
    <div
      style={{
        position: 'fixed', inset: 0,
        pointerEvents: 'none',
        background:
          'linear-gradient(105deg, transparent 38%, rgba(140,210,255,0.07) 50%, transparent 62%)',
        animation: 'corvus-shimmer 9s linear infinite',
        mixBlendMode: 'screen',
        zIndex: 2,
        willChange: 'transform',
      }}
    />
  )
}

// ── Subtle film grain via SVG noise (single texture, no per-frame work) ──────

const NOISE_URI = (() => {
  if (typeof document === 'undefined') return ''
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="200" height="200">
    <filter id="n">
      <feTurbulence type="fractalNoise" baseFrequency="0.9" numOctaves="2" stitchTiles="stitch"/>
      <feColorMatrix values="0 0 0 0 0  0 0 0 0 0  0 0 0 0 0  0 0 0 0.5 0"/>
    </filter>
    <rect width="100%" height="100%" filter="url(#n)" opacity="0.6"/>
  </svg>`
  return `url("data:image/svg+xml;utf8,${encodeURIComponent(svg)}")`
})()

function FilmGrain() {
  return (
    <div style={{
      position: 'fixed', inset: 0, zIndex: 5, pointerEvents: 'none',
      backgroundImage: NOISE_URI,
      backgroundRepeat: 'repeat',
      backgroundSize: '200px 200px',
      opacity: 0.035,
      mixBlendMode: 'overlay',
    }} />
  )
}

// ── Subtle mouse-parallax — translates focal image a few pixels opposite the
// cursor for depth illusion. Throttled to rAF, single CSS variable on root.

function useMouseParallax() {
  useEffect(() => {
    let raf = 0
    let nx = 0, ny = 0, cx = 0, cy = 0
    const onMove = (e: MouseEvent) => {
      nx = (e.clientX / window.innerWidth  - 0.5) * 2
      ny = (e.clientY / window.innerHeight - 0.5) * 2
    }
    const tick = () => {
      cx += (nx - cx) * 0.04
      cy += (ny - cy) * 0.04
      document.documentElement.style.setProperty('--corvus-px', cx.toFixed(3))
      document.documentElement.style.setProperty('--corvus-py', cy.toFixed(3))
      raf = requestAnimationFrame(tick)
    }
    window.addEventListener('mousemove', onMove)
    raf = requestAnimationFrame(tick)
    return () => {
      window.removeEventListener('mousemove', onMove)
      cancelAnimationFrame(raf)
    }
  }, [])
}

// ── Environmental atmosphere — drifting particles across the FULL viewport so
// the image edges feel continuous with the rest of the monitor. Pure 2D canvas,
// no WebGL, < 200 particles, very cheap. Pauses when tab is hidden.

function EnvironmentalAtmosphere() {
  const canvasRef = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const dpr = Math.min(window.devicePixelRatio || 1, 1.5)
    let w = 0, h = 0
    const resize = () => {
      w = window.innerWidth
      h = window.innerHeight
      canvas.width = w * dpr
      canvas.height = h * dpr
      canvas.style.width = w + 'px'
      canvas.style.height = h + 'px'
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    }
    resize()
    window.addEventListener('resize', resize)

    const N = 70
    const particles = Array.from({ length: N }, () => ({
      x: Math.random() * w,
      y: Math.random() * h,
      r: 0.3 + Math.random() * 1.1,
      vx: (Math.random() - 0.5) * 0.06,
      vy: -(0.02 + Math.random() * 0.08),
      a: 0.05 + Math.random() * 0.35,
      tw: Math.random() * Math.PI * 2,
    }))

    let raf = 0
    let lastT = performance.now()
    let running = !document.hidden
    const onVis = () => { running = !document.hidden; if (running) tick(performance.now()) }
    document.addEventListener('visibilitychange', onVis)

    const tick = (now: number) => {
      if (!running) return
      const dt = Math.min(40, now - lastT)
      lastT = now
      ctx.clearRect(0, 0, w, h)
      for (let i = 0; i < N; i++) {
        const p = particles[i]
        p.x += p.vx * dt * 0.06
        p.y += p.vy * dt * 0.06
        p.tw += dt * 0.001
        if (p.y < -10) { p.y = h + 10; p.x = Math.random() * w }
        if (p.x < -10) p.x = w + 10
        if (p.x >  w + 10) p.x = -10
        const tw = (Math.sin(p.tw) + 1) * 0.5
        const alpha = p.a * (0.4 + tw * 0.6)
        ctx.beginPath()
        ctx.fillStyle = `rgba(140, 200, 255, ${alpha})`
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2)
        ctx.fill()
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)

    return () => {
      cancelAnimationFrame(raf)
      document.removeEventListener('visibilitychange', onVis)
      window.removeEventListener('resize', resize)
    }
  }, [])

  return (
    <canvas
      ref={canvasRef}
      style={{
        position: 'fixed', inset: 0,
        width: '100vw', height: '100vh',
        pointerEvents: 'none',
        zIndex: 3,
        mixBlendMode: 'screen',
      }}
    />
  )
}

// ── Tiny audio waveform (overlay only on BLOOM) ──────────────────────────────

function Waveform({ active }: { active: boolean }) {
  const bars = 56
  const refs = useRef<Array<HTMLDivElement | null>>([])

  useEffect(() => {
    if (!active) return
    let raf = 0
    const tick = () => {
      const t = performance.now() / 1000
      for (let i = 0; i < bars; i++) {
        const el = refs.current[i]
        if (!el) continue
        const center = (i - bars / 2) / bars
        const envelope = Math.exp(-center * center * 6)
        const wobble = 0.35 + Math.abs(Math.sin(t * 5 + i * 0.5)) * 0.6
        const h = envelope * wobble * 26 + 1.5
        el.style.height = `${h}px`
        el.style.opacity = String(0.35 + envelope * 0.55)
      }
      raf = requestAnimationFrame(tick)
    }
    tick()
    return () => cancelAnimationFrame(raf)
  }, [active])

  return (
    <div style={{
      display: 'flex', alignItems: 'center', gap: 2.5,
      height: 32, justifyContent: 'center',
      filter: 'drop-shadow(0 0 6px rgba(127,205,255,0.4))',
    }}>
      {Array.from({ length: bars }).map((_, i) => (
        <div
          key={i}
          ref={el => { refs.current[i] = el }}
          style={{
            width: 2, height: 2,
            background: '#7FCDFF',
            borderRadius: 1,
            transition: 'height 0.06s linear',
          }}
        />
      ))}
    </div>
  )
}

// ── Optional LIVE BRAIN OVERLAY — only mounted when explicitly enabled ───────
// This is the procedural neural layer that can sit on top of the brain image.
// Lazy-imported so the idle/bloom paths never pay for Three.js.

import { lazy, Suspense } from 'react'
const LiveBrainOverlay = lazy(() => import('./LiveBrainOverlay'))

// ── Main component ───────────────────────────────────────────────────────────

interface Props {
  realNodes?: RealNode[]
  initialState?: BloomState
  forcedState?: BloomState | null
}

export default function CorvusBloom({
  realNodes = [],
  initialState = 'idle',
  forcedState = null,
}: Props) {
  const [state, setState] = useState<BloomState>(initialState)
  const [now, setNow] = useState(() => new Date())
  const [liveOverlay, setLiveOverlay] = useState(false)
  const [transcript, setTranscript] = useState<string>('')
  const [videoFallback, setVideoFallback] = useState(false)
  const [webcamOn, setWebcamOn] = useState(false)
  const transcriptTimer = useRef<number | null>(null)
  useMouseParallax()

  // Time tick
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000)
    return () => window.clearInterval(id)
  }, [])

  // Listen for backend state transitions + transcripts
  useEffect(() => {
    if (forcedState) { setState(forcedState); return }
    const handler = (e: Event) => {
      const msg = (e as CustomEvent).detail
      if (msg.type === 'brain_thinking') {
        if (msg.data?.active === false) setState(s => s === 'bloom' ? 'idle' : s)
        else setState('bloom')
      }
      if (msg.type === 'brain_open')  setState('brain')
      if (msg.type === 'brain_close') setState('idle')
      if (msg.type === 'voice_listening') setState('bloom')
      if (msg.type === 'transcript' && msg.data?.text) {
        setTranscript(msg.data.text)
        if (transcriptTimer.current) window.clearTimeout(transcriptTimer.current)
        transcriptTimer.current = window.setTimeout(() => setTranscript(''), 4000)
      }
    }
    window.addEventListener('corvus_ws', handler)
    return () => window.removeEventListener('corvus_ws', handler)
  }, [forcedState])

  // Live derived data — picks the most-recently-modified Obsidian note
  const recentNode = useMemo(() => {
    if (!realNodes.length) return null
    return [...realNodes].sort((a, b) => (b.modified_ts ?? 0) - (a.modified_ts ?? 0))[0]
  }, [realNodes])

  const timeStr = useMemo(() => {
    const h = now.getHours() % 12 || 12
    const m = String(now.getMinutes()).padStart(2, '0')
    const ampm = now.getHours() >= 12 ? 'PM' : 'AM'
    return `${h}:${m} ${ampm}`
  }, [now])

  const handleStateChange = useCallback((s: BloomState) => {
    setState(s)
    if (s !== 'brain') setLiveOverlay(false)
  }, [])

  const stateLabel = state === 'idle' ? 'IDLE'
    : state === 'bloom' ? 'BLOOM'
    : 'NEURAL BRAIN OPEN'
  const stateNum = state === 'idle' ? '01' : state === 'bloom' ? '02' : '03'

  const baseLabel = {
    fontFamily: 'Share Tech Mono, monospace',
    color: 'rgba(207,233,255,0.65)',
    fontSize: 11,
    letterSpacing: 3,
    fontWeight: 300 as const,
    lineHeight: 1.4,
  }

  return (
    <div style={{
      position: 'fixed', inset: 0,
      width: '100vw', height: '100vh',
      background: '#000000',
      overflow: 'hidden',
      fontFamily: 'Share Tech Mono, monospace',
      color: '#CFE9FF',
      userSelect: 'none',
    }}>
      {/* ── FULLSCREEN CINEMATIC MEDIA — video loop preferred (alive base),
              static image fallback. Wrapped in the breathing class for an
              extra 9s brightness inhale on top of whatever the video is
              already doing. ── */}
      <div className="corvus-breathe" style={{
        position: 'fixed', inset: 0, zIndex: 1, pointerEvents: 'none',
      }}>
        {(['idle','bloom','brain'] as BloomState[]).map(s => (
          <MediaPlate
            key={s}
            state={s}
            active={state === s}
            fallback={videoFallback}
            onVideoFail={() => setVideoFallback(true)}
          />
        ))}
      </div>

      {/* ── Atmospheric particle field across the full monitor — extends the
              cropped image environment outward into the surrounding space ── */}
      <EnvironmentalAtmosphere />

      {/* ── Sparse twinkling starfield fills the outer monitor space around
              the contained focal image with dimensional depth ── */}
      <DeepStarField />

      {/* ── LIVING LAYER per mode — independent motion atop the static image
              (rings rotating, nodes pulsing, signals traveling, orb breathing).
              Mounted exclusively for the active state so we never pay for
              animations the user can't see. ── */}
      {state === 'idle'  && <LivingIdle />}
      {state === 'bloom' && <LivingBloom />}
      {state === 'brain' && <LivingBrain />}
      <LivingLayerStyles />


      {/* ── Optional LIVE BRAIN OVERLAY (only on BRAIN state) ── */}
      {state === 'brain' && liveOverlay && (
        <div style={{ position: 'fixed', inset: 0, zIndex: 1, pointerEvents: 'none', opacity: 0.55, mixBlendMode: 'screen' }}>
          <Suspense fallback={null}>
            <LiveBrainOverlay realNodes={realNodes} />
          </Suspense>
        </div>
      )}

      {/* ── Minimal lens vignette — only darkens the extreme corners so the
              now-fullscreen image keeps its own atmospheric falloff. ── */}
      <div style={{
        position: 'fixed', inset: 0, zIndex: 4, pointerEvents: 'none',
        background:
          'radial-gradient(ellipse 100% 100% at 50% 50%, transparent 0%, transparent 80%, rgba(0,0,0,0.35) 100%)',
      }} />

      {/* ── Top-right mode buttons (translucent, fade in on hover) ── */}
      <div
        style={{
          position: 'absolute', top: 28, right: 32, zIndex: 6,
          display: 'flex', gap: 6,
          opacity: 0.45,
          transition: 'opacity 0.35s ease',
        }}
        onMouseEnter={(e) => { (e.currentTarget as HTMLDivElement).style.opacity = '1' }}
        onMouseLeave={(e) => { (e.currentTarget as HTMLDivElement).style.opacity = '0.45' }}
      >
        {(['idle','bloom','brain'] as BloomState[]).map(s => (
          <button
            key={s}
            onClick={() => handleStateChange(s)}
            style={{
              background: state === s ? 'rgba(92,192,255,0.08)' : 'transparent',
              backdropFilter: 'blur(8px)',
              WebkitBackdropFilter: 'blur(8px)',
              border: state === s ? '1px solid rgba(92,192,255,0.4)' : '1px solid rgba(207,233,255,0.1)',
              color: state === s ? '#5CC0FF' : 'rgba(207,233,255,0.55)',
              padding: '5px 12px',
              fontSize: 9, letterSpacing: 2.5,
              cursor: 'pointer',
              fontFamily: 'inherit',
              transition: 'all 0.2s ease',
            }}
          >{s.toUpperCase()}</button>
        ))}
        {state === 'brain' && (
          <button
            onClick={() => setLiveOverlay(o => !o)}
            style={{
              marginLeft: 6,
              background: liveOverlay ? 'rgba(255,176,112,0.12)' : 'transparent',
              backdropFilter: 'blur(8px)',
              WebkitBackdropFilter: 'blur(8px)',
              border: liveOverlay ? '1px solid rgba(255,176,112,0.5)' : '1px solid rgba(207,233,255,0.1)',
              color: liveOverlay ? '#FFB070' : 'rgba(207,233,255,0.45)',
              padding: '5px 10px',
              fontSize: 9, letterSpacing: 2,
              cursor: 'pointer',
              fontFamily: 'inherit',
              transition: 'all 0.2s ease',
            }}
            title="Overlay live Obsidian nodes on the brain image"
          >LIVE</button>
        )}
        {/* CAM toggle — opens a small webcam PiP for self-view */}
        <button
          onClick={() => setWebcamOn(o => !o)}
          style={{
            marginLeft: 6,
            background: webcamOn ? 'rgba(92,192,255,0.12)' : 'transparent',
            backdropFilter: 'blur(8px)',
            WebkitBackdropFilter: 'blur(8px)',
            border: webcamOn ? '1px solid rgba(92,192,255,0.5)' : '1px solid rgba(207,233,255,0.1)',
            color: webcamOn ? '#5CC0FF' : 'rgba(207,233,255,0.45)',
            padding: '5px 10px',
            fontSize: 9, letterSpacing: 2,
            cursor: 'pointer',
            fontFamily: 'inherit',
            transition: 'all 0.2s ease',
          }}
          title="Toggle webcam self-view"
        >CAM</button>
      </div>

      {/* Webcam picture-in-picture (only mounted when toggled on) */}
      <WebcamFeed enabled={webcamOn} />

      {/* ── BLOOM: live waveform overlaid where the image expects one ── */}
      {state === 'bloom' && (
        <div style={{
          position: 'absolute', bottom: '14%', left: 0, right: 0,
          display: 'flex', justifyContent: 'center', zIndex: 5,
        }}>
          <Waveform active />
        </div>
      )}

      {/* ── Voice transcript overlay (shows when user is talking) ── */}
      {transcript && (
        <div style={{
          position: 'absolute', bottom: '22%', left: 0, right: 0,
          textAlign: 'center', zIndex: 5,
          fontFamily: 'Share Tech Mono, monospace',
          fontSize: 14, letterSpacing: 1.5,
          color: 'rgba(207,233,255,0.85)',
          textShadow: '0 0 14px rgba(92,192,255,0.5)',
          padding: '0 15%',
          animation: 'corvus-fadein 0.3s ease',
        }}>
          {transcript}
        </div>
      )}

      {/* Image-missing hint (only shows if all three images fail to load) */}
      <NoImageHint />

      <style>{`
        @keyframes corvus-fadein {
          from { opacity: 0; transform: translateY(6px); }
          to   { opacity: 1; transform: translateY(0); }
        }
        @keyframes corvus-pulse {
          0%, 100% { opacity: 0;    transform: scale(0.4); }
          50%      { opacity: 0.85; transform: scale(1.4); }
        }
        @keyframes corvus-shimmer {
          0%   { transform: translateX(-120%) skewX(-12deg); }
          100% { transform: translateX(120%)  skewX(-12deg); }
        }
        /* Ultra-slow breathing on the focal image — brightness only so the
           image never goes blurry, just gently inhales/exhales energy. */
        @keyframes corvus-breathe {
          0%, 100% { filter: brightness(0.98); }
          50%      { filter: brightness(1.05); }
        }
        .corvus-breathe { animation: corvus-breathe 9s ease-in-out infinite; }

        /* Corner atmospheric glows — slow, low-opacity, offset phases so the
           edges of the monitor feel alive with ambient energy. */
        .corvus-corner {
          position: absolute;
          width: 55vw; height: 55vh;
          background: radial-gradient(circle, rgba(60,160,230,0.18) 0%, transparent 65%);
          mix-blend-mode: screen;
          opacity: 0.7;
          animation: corvus-corner-pulse 11s ease-in-out infinite;
          pointer-events: none;
          will-change: opacity, transform;
        }
        .corvus-corner-tl { top: -25vh; left: -25vw; }
        .corvus-corner-tr { top: -25vh; right: -25vw; animation-delay: -2.8s; }
        .corvus-corner-bl { bottom: -25vh; left: -25vw; animation-delay: -5.5s;
          background: radial-gradient(circle, rgba(80,180,240,0.22) 0%, transparent 65%); }
        .corvus-corner-br { bottom: -25vh; right: -25vw; animation-delay: -8.2s;
          background: radial-gradient(circle, rgba(255,140,80,0.08) 0%, transparent 60%); }
        @keyframes corvus-corner-pulse {
          0%, 100% { opacity: 0.45; transform: scale(1); }
          50%      { opacity: 0.85; transform: scale(1.08); }
        }
        /* Slow twinkle for the deep starfield — stars individually breathe
           on/off so the outer monitor space feels dimensional. */
        @keyframes corvus-twinkle {
          0%, 100% { opacity: 0; }
          25%      { opacity: 0.55; }
          50%      { opacity: 0.9; }
          75%      { opacity: 0.4; }
        }
      `}</style>
    </div>
  )
}

// Show a one-time hint if the user hasn't placed the three reference images
// in `public/corvus/` yet. The hint disappears as soon as any image loads.

function NoImageHint() {
  const [show, setShow] = useState(true)
  useEffect(() => {
    const t = window.setTimeout(() => {
      const imgs = document.querySelectorAll('img')
      let anyLoaded = false
      imgs.forEach(i => { if ((i as HTMLImageElement).naturalWidth > 0) anyLoaded = true })
      if (anyLoaded) setShow(false)
    }, 800)
    return () => window.clearTimeout(t)
  }, [])

  if (!show) return null

  return (
    <div style={{
      position: 'absolute', top: '50%', left: '50%',
      transform: 'translate(-50%, -50%)',
      padding: '18px 28px',
      background: 'rgba(0,0,0,0.65)',
      border: '1px solid rgba(207,233,255,0.18)',
      borderRadius: 4,
      zIndex: 10,
      fontFamily: 'Share Tech Mono, monospace',
      fontSize: 11,
      letterSpacing: 2,
      color: 'rgba(207,233,255,0.75)',
      lineHeight: 1.6,
      textAlign: 'center',
    }}>
      drop your reference images into<br />
      <span style={{ color: '#5CC0FF' }}>frontend/public/corvus/</span><br />
      <span style={{ opacity: 0.7 }}>idle.png · bloom.png · brain.png</span>
    </div>
  )
}
