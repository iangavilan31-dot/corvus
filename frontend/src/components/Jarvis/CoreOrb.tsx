import { useRef, useEffect, useMemo } from 'react'
import { getBands, micActive } from '../Realtime/audioAnalyser'

const PARTICLE_COUNT = 200
const BASE_R = 145

interface Particle {
  theta: number
  phi: number
  r: number
  speed: number
  size: number
}

const STATE_COLORS: Record<string, string> = {
  idle:       '#00D4FF',
  listening:  '#00FF88',
  processing: '#FF9500',
  speaking:   '#FF9500',
  analyzing:  '#4488FF',
  offline:    '#FF3355',
}

const STATE_SPEED: Record<string, number> = {
  idle: 1, listening: 2.5, processing: 3.5, speaking: 3.5, analyzing: 2, offline: 0.3,
}

function buildParticles(): Particle[] {
  return Array.from({ length: PARTICLE_COUNT }, () => ({
    theta: Math.random() * Math.PI * 2,
    phi:   Math.acos(2 * Math.random() - 1),
    r:     BASE_R * (0.72 + Math.random() * 0.32),
    speed: (0.0008 + Math.random() * 0.0018) * (Math.random() < 0.5 ? 1 : -1),
    size:  0.7 + Math.random() * 1.6,
  }))
}

export function CoreOrb({ state }: { state: string }) {
  const canvasRef  = useRef<HTMLCanvasElement>(null)
  const particles  = useMemo(buildParticles, [])
  const frameRef   = useRef(0)
  const tRef       = useRef(0)
  const stateRef   = useRef(state)

  useEffect(() => { stateRef.current = state }, [state])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')!

    const resize = () => {
      canvas.width  = canvas.offsetWidth
      canvas.height = canvas.offsetHeight
    }
    resize()
    const ro = new ResizeObserver(resize)
    ro.observe(canvas)

    const draw = () => {
      const s     = stateRef.current
      const color = STATE_COLORS[s] ?? '#00D4FF'
      const speed = STATE_SPEED[s]  ?? 1
      const W     = canvas.width
      const H     = canvas.height
      const cx    = W / 2
      const cy    = H / 2

      ctx.clearRect(0, 0, W, H)
      tRef.current += 0.006 * speed
      const t     = tRef.current
      const pulse = 0.5 + 0.5 * Math.sin(t * 1.8)

      // Voice-reactive swell — the RightHUD waveform samples the shared
      // analyser every frame; here we only read the smoothed level.
      const voice = micActive() ? getBands().level : 0

      // ── core glow ──────────────────────────────────────────────────────────
      const coreR = 22 + pulse * 12 + voice * 26
      const core  = ctx.createRadialGradient(cx, cy, 0, cx, cy, coreR)
      core.addColorStop(0,   '#FFFFFF')
      core.addColorStop(0.3, color + 'EE')
      core.addColorStop(1,   color + '00')
      ctx.beginPath()
      ctx.arc(cx, cy, coreR, 0, Math.PI * 2)
      ctx.fillStyle = core
      ctx.fill()

      // ── outer halo ─────────────────────────────────────────────────────────
      const halo = ctx.createRadialGradient(cx, cy, BASE_R * 0.55, cx, cy, BASE_R * 1.15)
      halo.addColorStop(0,   color + '00')
      halo.addColorStop(0.5, color + '18')
      halo.addColorStop(1,   color + '00')
      ctx.beginPath()
      ctx.arc(cx, cy, BASE_R * 1.15, 0, Math.PI * 2)
      ctx.fillStyle = halo
      ctx.fill()

      // ── particles ──────────────────────────────────────────────────────────
      for (const p of particles) {
        p.theta += p.speed * speed

        const cosT  = Math.cos(p.theta + t * 0.08)
        const sinT  = Math.sin(p.theta + t * 0.08)
        const sinPhi = Math.sin(p.phi)
        const cosPhi = Math.cos(p.phi)

        const x3 = p.r * sinPhi * cosT
        const y3 = p.r * cosPhi
        const z3 = p.r * sinPhi * sinT

        const sx = cx + x3
        const sy = cy + y3 * 0.44

        const depth   = (z3 + p.r) / (2 * p.r)  // 0..1
        const opacity = Math.max(0.08, 0.15 + depth * 0.85)
        const radius  = p.size * (0.45 + depth * 0.55)

        const hex = Math.round(opacity * 255).toString(16).padStart(2, '0')
        ctx.beginPath()
        ctx.arc(sx, sy, radius, 0, Math.PI * 2)
        ctx.fillStyle = color + hex
        ctx.fill()
      }

      // ── inner ring (dashed ellipse) ────────────────────────────────────────
      ctx.save()
      ctx.setLineDash([5, 7])
      ctx.lineWidth   = 1
      ctx.strokeStyle = color + '55'
      ctx.beginPath()
      const r1 = BASE_R + 22
      ctx.ellipse(cx, cy, r1, r1 * 0.44, 0, 0, Math.PI * 2)
      ctx.stroke()
      ctx.restore()

      // ── outer ring with tick marks ─────────────────────────────────────────
      const r2 = BASE_R + 52
      ctx.setLineDash([])
      ctx.lineWidth   = 1
      ctx.strokeStyle = color + '28'
      ctx.beginPath()
      ctx.arc(cx, cy, r2, 0, Math.PI * 2)
      ctx.stroke()

      const TICKS = 36
      for (let i = 0; i < TICKS; i++) {
        const angle  = (i / TICKS) * Math.PI * 2
        const isMaj  = i % 9 === 0
        const isMid  = i % 3 === 0
        const len    = isMaj ? 12 : isMid ? 7 : 4
        const ox     = cx + r2 * Math.cos(angle)
        const oy     = cy + r2 * Math.sin(angle)
        ctx.strokeStyle = isMaj ? color + '88' : isMid ? color + '50' : color + '30'
        ctx.lineWidth   = isMaj ? 1.5 : 1
        ctx.beginPath()
        ctx.moveTo(ox, oy)
        ctx.lineTo(cx + (r2 + len) * Math.cos(angle), cy + (r2 + len) * Math.sin(angle))
        ctx.stroke()
      }

      frameRef.current = requestAnimationFrame(draw)
    }

    frameRef.current = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(frameRef.current)
      ro.disconnect()
    }
  }, [particles])

  return (
    <canvas
      ref={canvasRef}
      style={{ width: '100%', height: '100%', display: 'block' }}
    />
  )
}
