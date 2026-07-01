import { useEffect, useRef } from 'react'

interface Props {
  state: string  // 'idle' | 'listening' | 'processing' | 'speaking' | 'analyzing' | 'offline'
  nodeCount: number
}

interface Particle {
  x: number
  y: number
  vx: number
  vy: number
  radius: number
  opacity: number
  phase: number
  phaseSpeed: number
}

interface MemoryNode {
  x: number
  y: number
  phase: number
}

interface FlashEdge {
  aIdx: number
  bIdx: number
  createdAt: number
}

const STATE_CONFIG: Record<string, {
  speed: number
  color: string
  particleOpacity: number
}> = {
  idle:       { speed: 0.3,  color: '#00D4FF', particleOpacity: 0.18 },
  offline:    { speed: 0.1,  color: '#FF3355', particleOpacity: 0.10 },
  listening:  { speed: 0.6,  color: '#00FF88', particleOpacity: 0.30 },
  processing: { speed: 1.0,  color: '#FF6B00', particleOpacity: 0.40 },
  speaking:   { speed: 0.8,  color: '#FF6B00', particleOpacity: 0.35 },
  analyzing:  { speed: 0.7,  color: '#0066FF', particleOpacity: 0.28 },
}

const PARTICLE_COUNT = 55
const MEMORY_NODE_COUNT = 8
const LINE_DIST = 120

function getFibonacciPositions(count: number, w: number, h: number): Array<{ x: number; y: number }> {
  const phi = (1 + Math.sqrt(5)) / 2
  const positions: Array<{ x: number; y: number }> = []
  for (let i = 0; i < count; i++) {
    const t = i / count
    const angle = 2 * Math.PI * phi * i
    const r = Math.sqrt(t)
    // Map from unit circle to canvas with padding
    const px = 0.15 + r * 0.7 * Math.cos(angle) * 0.5 + 0.35
    const py = 0.15 + r * 0.7 * Math.sin(angle) * 0.5 + 0.35
    positions.push({ x: px * w, y: py * h })
  }
  return positions
}

function hexToRgb(hex: string): [number, number, number] {
  const r = parseInt(hex.slice(1, 3), 16)
  const g = parseInt(hex.slice(3, 5), 16)
  const b = parseInt(hex.slice(5, 7), 16)
  return [r, g, b]
}

export function AmbientCanvas({ state, nodeCount }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const animRef = useRef<number>()
  const lastFrameRef = useRef<number>(0)
  const particlesRef = useRef<Particle[]>([])
  const memoryNodesRef = useRef<MemoryNode[]>([])
  const flashEdgesRef = useRef<FlashEdge[]>([])
  const lastFlashRef = useRef<number>(0)
  const scanBarYRef = useRef<number>(0)
  const ringsRef = useRef<Array<{ r: number; opacity: number; createdAt: number }>>([])
  const lastRingRef = useRef<number>(0)

  const stateRef = useRef(state)
  stateRef.current = state
  const nodeCountRef = useRef(nodeCount)
  nodeCountRef.current = nodeCount

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    // ── Resize ──────────────────────────────────────────────────────────────
    const resize = () => {
      canvas.width = canvas.offsetWidth
      canvas.height = canvas.offsetHeight
      // Re-place memory nodes on resize
      memoryNodesRef.current = getFibonacciPositions(MEMORY_NODE_COUNT, canvas.width, canvas.height).map((p, i) => ({
        x: p.x,
        y: p.y,
        phase: (i / MEMORY_NODE_COUNT) * Math.PI * 2,
      }))
    }
    resize()
    window.addEventListener('resize', resize)

    // ── Init particles ───────────────────────────────────────────────────────
    particlesRef.current = Array.from({ length: PARTICLE_COUNT }, () => ({
      x: Math.random() * canvas.width,
      y: Math.random() * canvas.height,
      vx: (Math.random() - 0.5) * 0.8,
      vy: (Math.random() - 0.5) * 0.8,
      radius: 1 + Math.random() * 1.5,
      opacity: 0.1 + Math.random() * 0.5,
      phase: Math.random() * Math.PI * 2,
      phaseSpeed: 0.008 + Math.random() * 0.015,
    }))

    // ── Render loop ──────────────────────────────────────────────────────────
    const draw = (now: number) => {
      animRef.current = requestAnimationFrame(draw)

      if (document.hidden) return

      const currentState = stateRef.current
      const fps = currentState === 'idle' ? 20 : 30
      const interval = 1000 / fps
      if (now - lastFrameRef.current < interval) return
      lastFrameRef.current = now

      const cfg = STATE_CONFIG[currentState] ?? STATE_CONFIG.idle
      const [cr, cg, cb] = hexToRgb(cfg.color)
      const w = canvas.width
      const h = canvas.height
      const cx = w / 2
      const cy = h / 2

      ctx.clearRect(0, 0, w, h)

      // ── Update & draw particles ────────────────────────────────────────────
      const particles = particlesRef.current
      const speed = cfg.speed

      for (let i = 0; i < particles.length; i++) {
        const p = particles[i]

        p.phase += p.phaseSpeed
        p.x += p.vx * speed
        p.y += p.vy * speed

        // Bounce
        if (p.x < 0)  { p.x = 0;  p.vx = Math.abs(p.vx) }
        if (p.x > w)  { p.x = w;  p.vx = -Math.abs(p.vx) }
        if (p.y < 0)  { p.y = 0;  p.vy = Math.abs(p.vy) }
        if (p.y > h)  { p.y = h;  p.vy = -Math.abs(p.vy) }

        // Speaking: cluster toward center
        if (currentState === 'speaking') {
          const dx = cx - p.x
          const dy = cy - p.y
          p.vx += dx * 0.00008
          p.vy += dy * 0.00008
          const spd = Math.hypot(p.vx, p.vy)
          if (spd > 1.5) { p.vx = (p.vx / spd) * 1.5; p.vy = (p.vy / spd) * 1.5 }
        }

        const pulsedOpacity = cfg.particleOpacity * (0.7 + 0.3 * Math.sin(p.phase))
        ctx.beginPath()
        ctx.arc(p.x, p.y, p.radius, 0, Math.PI * 2)
        ctx.fillStyle = `rgba(${cr},${cg},${cb},${pulsedOpacity})`
        ctx.fill()
      }

      // ── Particle connection lines — single batched stroke per opacity bucket ─
      // Group by opacity bucket (0.05 increments) to minimize ctx state changes.
      ctx.lineWidth = 0.5
      const LINE_DIST_SQ = LINE_DIST * LINE_DIST
      ctx.beginPath()
      for (let i = 0; i < particles.length; i++) {
        for (let j = i + 1; j < particles.length; j++) {
          const dx = particles[i].x - particles[j].x
          const dy = particles[i].y - particles[j].y
          const distSq = dx * dx + dy * dy
          if (distSq < LINE_DIST_SQ) {
            ctx.moveTo(particles[i].x, particles[i].y)
            ctx.lineTo(particles[j].x, particles[j].y)
          }
        }
      }
      ctx.strokeStyle = `rgba(${cr},${cg},${cb},0.09)`
      ctx.stroke()

      // ── Background waveform (bottom third) ────────────────────────────────
      const waveBaseY = h * 0.67
      const waveBottom = h
      const waveHeight = (waveBottom - waveBaseY) / 3

      const waveConfigs = [
        { freq: 0.008, amp: waveHeight * 0.4, speed: 0.0004, phase: 0 },
        { freq: 0.012, amp: waveHeight * 0.3, speed: 0.0006, phase: Math.PI * 0.66 },
        { freq: 0.006, amp: waveHeight * 0.5, speed: 0.0003, phase: Math.PI * 1.33 },
      ]

      const waveOpacityBase = currentState === 'listening' ? 0.12
        : currentState === 'speaking' ? 0.14 : 0.06
      const t = now * 0.001

      ctx.lineWidth = 1
      for (const wc of waveConfigs) {
        ctx.beginPath()
        for (let x = 0; x < w; x += 2) {
          const y = waveBaseY + waveHeight + Math.sin(x * wc.freq + t * wc.speed * 1000 + wc.phase) * wc.amp
          if (x === 0) ctx.moveTo(x, y)
          else ctx.lineTo(x, y)
        }
        ctx.strokeStyle = `rgba(${cr},${cg},${cb},${waveOpacityBase})`
        ctx.stroke()
      }

      // ── Memory nodes ───────────────────────────────────────────────────────
      const memNodes = memoryNodesRef.current
      for (const mn of memNodes) {
        mn.phase += 0.02
        const pulse = 0.5 + 0.5 * Math.sin(mn.phase)
        const r = 4 + pulse * 3

        ctx.beginPath()
        ctx.arc(mn.x, mn.y, r, 0, Math.PI * 2)
        ctx.fillStyle = `rgba(${cr},${cg},${cb},${0.25 + pulse * 0.25})`
        ctx.fill()

        // Outer glow ring
        ctx.beginPath()
        ctx.arc(mn.x, mn.y, r + 4, 0, Math.PI * 2)
        ctx.strokeStyle = `rgba(${cr},${cg},${cb},${0.08 + pulse * 0.1})`
        ctx.lineWidth = 1
        ctx.stroke()
      }

      // ── Node connections (based on nodeCount) ─────────────────────────────
      const activeConnections = Math.min(nodeCountRef.current, MEMORY_NODE_COUNT)
      for (let i = 0; i < activeConnections; i++) {
        const a = memNodes[i]
        const b = memNodes[(i + 1) % activeConnections]
        if (!a || !b) continue
        ctx.beginPath()
        ctx.moveTo(a.x, a.y)
        ctx.lineTo(b.x, b.y)
        ctx.strokeStyle = `rgba(${cr},${cg},${cb},0.35)`
        ctx.lineWidth = 1
        ctx.stroke()
      }

      // ── Processing: random flash edges ────────────────────────────────────
      if (currentState === 'processing') {
        if (now - lastFlashRef.current > 500) {
          lastFlashRef.current = now
          const aIdx = Math.floor(Math.random() * particles.length)
          let bIdx = Math.floor(Math.random() * particles.length)
          while (bIdx === aIdx) bIdx = Math.floor(Math.random() * particles.length)
          flashEdgesRef.current.push({ aIdx, bIdx, createdAt: now })
        }
        // Draw and expire flash edges (in-place splice to avoid new array allocation)
        const fe = flashEdgesRef.current
        for (let fi = fe.length - 1; fi >= 0; fi--) {
          const edge = fe[fi]
          const age = now - edge.createdAt
          if (age > 300) { fe.splice(fi, 1); continue }
          const fadeOpacity = (1 - age / 300) * 0.85
          const a = particles[edge.aIdx]
          const b = particles[edge.bIdx]
          ctx.beginPath()
          ctx.moveTo(a.x, a.y)
          ctx.lineTo(b.x, b.y)
          ctx.strokeStyle = `rgba(255,107,0,${fadeOpacity})`
          ctx.lineWidth = 1.5
          ctx.stroke()
        }
      }

      // ── Listening: expanding concentric rings from bottom center ──────────
      if (currentState === 'listening') {
        if (now - lastRingRef.current > 600) {
          lastRingRef.current = now
          ringsRef.current.push({ r: 0, opacity: 0.55, createdAt: now })
        }
        const rings = ringsRef.current
        for (let ri = rings.length - 1; ri >= 0; ri--) {
          const ring = rings[ri]
          const age = now - ring.createdAt
          if (age > 2000) { rings.splice(ri, 1); continue }
          const progress = age / 2000
          const radius   = progress * 200
          const alpha    = (1 - progress) * 0.45
          ctx.beginPath()
          ctx.arc(cx, h - 40, radius, 0, Math.PI * 2)
          ctx.strokeStyle = `rgba(0,255,136,${alpha})`
          ctx.lineWidth = 1.5
          ctx.stroke()
        }
      } else {
        ringsRef.current = []
        lastRingRef.current = 0
      }

      // ── Analyzing: horizontal scan bar sweeping top → bottom ──────────────
      if (currentState === 'analyzing') {
        scanBarYRef.current += (h / (3 * fps))  // 3s full sweep
        if (scanBarYRef.current > h) scanBarYRef.current = 0

        const barH = 40
        const gradient = ctx.createLinearGradient(0, scanBarYRef.current - barH, 0, scanBarYRef.current + barH)
        gradient.addColorStop(0,   'rgba(0,102,255,0)')
        gradient.addColorStop(0.5, 'rgba(0,102,255,0.04)')
        gradient.addColorStop(1,   'rgba(0,102,255,0)')
        ctx.fillStyle = gradient
        ctx.fillRect(0, scanBarYRef.current - barH, w, barH * 2)

        // Bright scan line
        ctx.beginPath()
        ctx.moveTo(0, scanBarYRef.current)
        ctx.lineTo(w, scanBarYRef.current)
        ctx.strokeStyle = 'rgba(0,102,255,0.18)'
        ctx.lineWidth = 1
        ctx.stroke()
      } else {
        scanBarYRef.current = 0
      }
    }

    animRef.current = requestAnimationFrame(draw)

    return () => {
      if (animRef.current) cancelAnimationFrame(animRef.current)
      window.removeEventListener('resize', resize)
    }
  }, [])

  return (
    <canvas
      ref={canvasRef}
      style={{
        position: 'fixed',
        inset: 0,
        width: '100%',
        height: '100%',
        zIndex: 2,
        pointerEvents: 'none',
      }}
    />
  )
}
