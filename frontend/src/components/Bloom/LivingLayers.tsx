// Living overlay layers for each CORVUS mode.
//
// The reference image acts as the cinematic base matte. These overlays add
// LIVE animated elements at the same screen positions as the image's focal
// points (orb, orbits, nodes) so the scene reads as alive — individual
// elements breathing/pulsing/firing independently while the base stays sharp.
//
// All overlays:
//  - Use mix-blend-mode: screen so they BRIGHTEN the image without occluding
//  - Pause when the tab is hidden
//  - Use CSS keyframes / lightweight 2D canvas — never Three.js for this layer
//  - Stay below the focal image's brightness so the image still dominates

import { useEffect, useMemo, useRef, useState } from 'react'

// ── Hook: tab-visibility pause for rAF-driven layers ─────────────────────────

function useVisible() {
  const [visible, setVisible] = useState(true)
  useEffect(() => {
    const onVis = () => setVisible(!document.hidden)
    document.addEventListener('visibilitychange', onVis)
    onVis()
    return () => document.removeEventListener('visibilitychange', onVis)
  }, [])
  return visible
}

// ── IDLE LIVING LAYER ────────────────────────────────────────────────────────
//
// Adds:
//   • A small pulsing core at the orb's image position (50%, 67%)
//   • A faint rising thread of particles above the orb
//   • A barely-perceptible fog drift across the lower half

export function LivingIdle() {
  return (
    <div style={{
      position: 'fixed', inset: 0, zIndex: 2, pointerEvents: 'none',
      mixBlendMode: 'screen',
    }}>
      {/* Pulsing core glow over the image's orb */}
      <div className="li-orb" style={{
        position: 'absolute',
        left: '50%', top: '67%',
        transform: 'translate(-50%, -50%)',
        width: 80, height: 80,
        borderRadius: '50%',
        background: 'radial-gradient(circle, rgba(180,225,255,0.55) 0%, rgba(90,170,255,0.2) 35%, transparent 70%)',
      }} />
      {/* Hot inner pulse */}
      <div className="li-core" style={{
        position: 'absolute',
        left: '50%', top: '67%',
        transform: 'translate(-50%, -50%)',
        width: 6, height: 6,
        borderRadius: '50%',
        background: '#FFFFFF',
        boxShadow: '0 0 16px rgba(180,225,255,0.85)',
      }} />
      {/* Rising thread of particles above the orb */}
      <RisingThread x="50%" y="64%" count={14} speed={0.6} reach={80} />
    </div>
  )
}

// ── BLOOM LIVING LAYER ───────────────────────────────────────────────────────
//
// Adds independent motion to match the image's bloom composition:
//   • 4 SVG orbital ellipses rotating at different speeds (counter-clockwise mix)
//   • A live pulsing core at the orb position
//   • A vertical particle column rising through the orbital cage
//   • A pulsing orange memory dot at the image's MEMORY marker position
//   • Traveling light packets along orbits

export function LivingBloom() {
  return (
    <div style={{
      position: 'fixed', inset: 0, zIndex: 2, pointerEvents: 'none',
      mixBlendMode: 'screen',
    }}>
      {/* Orbital rings — overlaid at the image's orbital cluster center */}
      <svg
        viewBox="-50 -50 100 100"
        preserveAspectRatio="xMidYMid meet"
        style={{
          position: 'absolute',
          left: '50%', top: '52%',
          transform: 'translate(-50%, -50%)',
          width: '55vw', height: '55vh',
          overflow: 'visible',
        }}
      >
        {/* Four rings at different tilts + speeds. The stroke dash + offset
            animation creates traveling light packets along each path. */}
        <g className="lb-ring lb-ring-1">
          <ellipse cx="0" cy="0" rx="42" ry="14"
            fill="none" stroke="rgba(140,210,255,0.45)" strokeWidth="0.15" />
          <ellipse cx="0" cy="0" rx="42" ry="14"
            fill="none" stroke="rgba(200,235,255,0.9)" strokeWidth="0.4"
            strokeDasharray="0.6 90" className="lb-trail" />
        </g>
        <g className="lb-ring lb-ring-2">
          <ellipse cx="0" cy="0" rx="36" ry="11"
            fill="none" stroke="rgba(140,210,255,0.35)" strokeWidth="0.15" />
          <ellipse cx="0" cy="0" rx="36" ry="11"
            fill="none" stroke="rgba(200,235,255,0.85)" strokeWidth="0.4"
            strokeDasharray="0.5 75" className="lb-trail2" />
        </g>
        <g className="lb-ring lb-ring-3">
          <ellipse cx="0" cy="0" rx="28" ry="8"
            fill="none" stroke="rgba(140,210,255,0.3)" strokeWidth="0.15" />
        </g>
        <g className="lb-ring lb-ring-4">
          <ellipse cx="0" cy="0" rx="46" ry="16"
            fill="none" stroke="rgba(140,210,255,0.25)" strokeWidth="0.12" />
        </g>
      </svg>

      {/* Live core pulsing over the bottom orb in the image */}
      <div className="li-core" style={{
        position: 'absolute',
        left: '50%', top: '78%',
        transform: 'translate(-50%, -50%)',
        width: 50, height: 50,
        borderRadius: '50%',
        background: 'radial-gradient(circle, rgba(220,240,255,0.85) 0%, rgba(120,200,255,0.3) 40%, transparent 70%)',
      }} />

      {/* Rising particle column */}
      <RisingThread x="50%" y="76%" count={26} speed={1.2} reach={260} />

      {/* Pulsing orange memory dot at the image's MEMORY marker spot */}
      <div className="li-memory" style={{
        position: 'absolute',
        left: '89%', top: '38%',
        transform: 'translate(-50%, -50%)',
        width: 7, height: 7,
        borderRadius: '50%',
        background: '#FFB070',
        boxShadow: '0 0 12px rgba(255,176,112,0.85)',
      }} />
    </div>
  )
}

// ── BRAIN LIVING LAYER ───────────────────────────────────────────────────────
//
// Adds independent motion to match the brain image:
//   • 10 pulsing node highlights at scattered positions
//   • 6 signal packets traveling along curved Bezier paths from periphery
//     toward the central core (mimics neural firing)
//   • Subtle line shimmer sweep

export function LivingBrain() {
  return (
    <div style={{
      position: 'fixed', inset: 0, zIndex: 2, pointerEvents: 'none',
      mixBlendMode: 'screen',
    }}>
      {/* Signal packets traveling along curved paths into the core */}
      <BrainSignals />

      {/* Pulsing nodes scattered across the brain image positions */}
      {[
        { x: '21%',  y: '28%' },
        { x: '34%',  y: '20%' },
        { x: '67%',  y: '20%' },
        { x: '74%',  y: '34%' },
        { x: '79%',  y: '70%' },
        { x: '57%',  y: '78%' },
        { x: '26%',  y: '70%' },
        { x: '18%',  y: '60%' },
        { x: '46%',  y: '32%' },
        { x: '50%',  y: '85%' },
      ].map((p, i) => (
        <div
          key={i}
          className="lb-node"
          style={{
            position: 'absolute',
            left: p.x, top: p.y,
            transform: 'translate(-50%, -50%)',
            width: 8, height: 8,
            borderRadius: '50%',
            background: '#9FE0FF',
            boxShadow: '0 0 14px rgba(140,210,255,0.85)',
            animationDelay: `${(i * 0.45) % 4}s`,
          }}
        />
      ))}

      {/* Active memory pulse — orange, at MEMORY 12.04.24 position */}
      <div
        className="lb-node lb-node-warm"
        style={{
          position: 'absolute',
          left: '80%', top: '42%',
          transform: 'translate(-50%, -50%)',
          width: 6, height: 6,
          borderRadius: '50%',
          background: '#FFB070',
          boxShadow: '0 0 16px rgba(255,176,112,0.9)',
        }}
      />

      {/* Live brightness pulse at the core */}
      <div
        className="lb-core"
        style={{
          position: 'absolute',
          left: '50%', top: '50%',
          transform: 'translate(-50%, -50%)',
          width: 90, height: 90,
          borderRadius: '50%',
          background: 'radial-gradient(circle, rgba(200,240,255,0.4) 0%, transparent 60%)',
        }}
      />
    </div>
  )
}

// ── Rising thread — Canvas2D particles rising from a focal point ─────────────

function RisingThread({
  x, y, count, speed, reach,
}: { x: string; y: string; count: number; speed: number; reach: number }) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const visible = useVisible()

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const dpr = Math.min(window.devicePixelRatio || 1, 1.5)
    const W = 180, H = reach
    canvas.width = W * dpr
    canvas.height = H * dpr
    canvas.style.width = W + 'px'
    canvas.style.height = H + 'px'
    ctx.setTransform(dpr, 0, 0, dpr, 0, 0)

    const ps = Array.from({ length: count }, () => ({
      x: W / 2 + (Math.random() - 0.5) * 18,
      y: H - Math.random() * H,
      vy: 0.2 + Math.random() * speed,
      r: 0.5 + Math.random() * 1.3,
      a: 0.2 + Math.random() * 0.6,
    }))

    let raf = 0
    let running = visible
    const tick = () => {
      if (!running) return
      ctx.clearRect(0, 0, W, H)
      for (const p of ps) {
        p.y -= p.vy
        if (p.y < 0) {
          p.y = H + 5
          p.x = W / 2 + (Math.random() - 0.5) * 18
        }
        const fade = p.y / H
        ctx.fillStyle = `rgba(180,225,255,${(p.a * fade).toFixed(3)})`
        ctx.beginPath()
        ctx.arc(p.x, p.y, p.r, 0, Math.PI * 2)
        ctx.fill()
      }
      raf = requestAnimationFrame(tick)
    }
    running = visible
    if (running) raf = requestAnimationFrame(tick)

    return () => cancelAnimationFrame(raf)
  }, [count, speed, reach, visible])

  return (
    <canvas
      ref={canvasRef}
      style={{
        position: 'absolute',
        left: x, top: y,
        transform: 'translate(-50%, -100%)',
        pointerEvents: 'none',
      }}
    />
  )
}

// ── Brain signal packets — Canvas2D traveling lights along Bezier curves ────

function BrainSignals() {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const visible = useVisible()

  // Precomputed curved paths in viewport coords. Each runs from an outer
  // node into the central core, mimicking a signal traveling inward.
  const paths = useMemo(() => ([
    { a: { x: 0.21, y: 0.28 }, b: { x: 0.50, y: 0.50 }, cp: { x: 0.30, y: 0.55 }, hue: 'cyan',  speed: 0.18 },
    { a: { x: 0.74, y: 0.34 }, b: { x: 0.50, y: 0.50 }, cp: { x: 0.68, y: 0.48 }, hue: 'cyan',  speed: 0.22 },
    { a: { x: 0.79, y: 0.70 }, b: { x: 0.50, y: 0.50 }, cp: { x: 0.70, y: 0.62 }, hue: 'cyan',  speed: 0.15 },
    { a: { x: 0.26, y: 0.70 }, b: { x: 0.50, y: 0.50 }, cp: { x: 0.32, y: 0.58 }, hue: 'cyan',  speed: 0.20 },
    { a: { x: 0.67, y: 0.20 }, b: { x: 0.50, y: 0.50 }, cp: { x: 0.55, y: 0.30 }, hue: 'warm',  speed: 0.12 },
    { a: { x: 0.50, y: 0.85 }, b: { x: 0.50, y: 0.50 }, cp: { x: 0.48, y: 0.72 }, hue: 'cyan',  speed: 0.25 },
  ]), [])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const dpr = Math.min(window.devicePixelRatio || 1, 1.5)
    let W = window.innerWidth
    let H = window.innerHeight
    const resize = () => {
      W = window.innerWidth; H = window.innerHeight
      canvas.width = W * dpr
      canvas.height = H * dpr
      canvas.style.width = W + 'px'
      canvas.style.height = H + 'px'
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    }
    resize()
    window.addEventListener('resize', resize)

    const phases = paths.map(() => Math.random())
    let raf = 0
    let lastT = performance.now()

    const tick = (now: number) => {
      if (!visible) return
      const dt = Math.min(40, now - lastT)
      lastT = now
      ctx.clearRect(0, 0, W, H)

      paths.forEach((p, i) => {
        phases[i] = (phases[i] + (dt / 1000) * p.speed) % 1
        const t = phases[i]
        // Quadratic Bezier point at t
        const ax = p.a.x * W, ay = p.a.y * H
        const bx = p.b.x * W, by = p.b.y * H
        const cx = p.cp.x * W, cy = p.cp.y * H
        const u = 1 - t
        const x = u * u * ax + 2 * u * t * cx + t * t * bx
        const y = u * u * ay + 2 * u * t * cy + t * t * by

        // Trail glow
        const r = 2.5
        const color = p.hue === 'warm'
          ? `rgba(255,180,110,${(0.95 - t * 0.5).toFixed(2)})`
          : `rgba(180,225,255,${(0.95 - t * 0.4).toFixed(2)})`
        const glow = p.hue === 'warm'
          ? 'rgba(255,180,110,0.7)'
          : 'rgba(140,210,255,0.7)'
        ctx.save()
        ctx.shadowBlur = 16
        ctx.shadowColor = glow
        ctx.fillStyle = color
        ctx.beginPath()
        ctx.arc(x, y, r, 0, Math.PI * 2)
        ctx.fill()
        ctx.restore()
      })

      raf = requestAnimationFrame(tick)
    }
    if (visible) raf = requestAnimationFrame(tick)

    return () => {
      cancelAnimationFrame(raf)
      window.removeEventListener('resize', resize)
    }
  }, [paths, visible])

  return (
    <canvas
      ref={canvasRef}
      style={{
        position: 'absolute', inset: 0,
        width: '100vw', height: '100vh',
        pointerEvents: 'none',
      }}
    />
  )
}

// ── Shared keyframes injected once ───────────────────────────────────────────

export function LivingLayerStyles() {
  return (
    <style>{`
      @keyframes li-orb-breathe {
        0%, 100% { opacity: 0.55; transform: translate(-50%, -50%) scale(0.92); }
        50%      { opacity: 0.95; transform: translate(-50%, -50%) scale(1.08); }
      }
      .li-orb { animation: li-orb-breathe 6s ease-in-out infinite; }

      @keyframes li-core-pulse {
        0%, 100% { opacity: 0.65; }
        50%      { opacity: 1; }
      }
      .li-core { animation: li-core-pulse 3.2s ease-in-out infinite; }

      @keyframes lb-ring-spin-1 { from { transform: rotate(0deg);   } to { transform: rotate(360deg);  } }
      @keyframes lb-ring-spin-2 { from { transform: rotate(0deg);   } to { transform: rotate(-360deg); } }
      .lb-ring          { transform-origin: 50% 50%; }
      .lb-ring-1        { animation: lb-ring-spin-1 38s linear infinite; }
      .lb-ring-2        { animation: lb-ring-spin-2 52s linear infinite; }
      .lb-ring-3        { animation: lb-ring-spin-1 65s linear infinite; }
      .lb-ring-4        { animation: lb-ring-spin-2 80s linear infinite; }

      @keyframes lb-trail-dash {
        from { stroke-dashoffset: 0;   }
        to   { stroke-dashoffset: -90; }
      }
      .lb-trail   { animation: lb-trail-dash 6s linear infinite; }
      .lb-trail2  { animation: lb-trail-dash 8s linear infinite; }

      @keyframes lb-node-pulse {
        0%, 100% { opacity: 0.3; transform: translate(-50%, -50%) scale(0.7); }
        50%      { opacity: 1;   transform: translate(-50%, -50%) scale(1.4); }
      }
      .lb-node { animation: lb-node-pulse 3.6s ease-in-out infinite; }

      @keyframes lb-memory-pulse {
        0%, 100% { opacity: 0.4; }
        50%      { opacity: 1;   }
      }
      .li-memory { animation: lb-memory-pulse 2.8s ease-in-out infinite; }

      @keyframes lb-core-breathe {
        0%, 100% { opacity: 0.45; transform: translate(-50%, -50%) scale(1);    }
        50%      { opacity: 0.85; transform: translate(-50%, -50%) scale(1.12); }
      }
      .lb-core { animation: lb-core-breathe 5s ease-in-out infinite; }
    `}</style>
  )
}
