// FrequencyRing — a soft, organic, volumetric energy corona that wraps the
// painted orb and breathes with your voice. NOT a flat polygon outline:
// it's an undulating membrane drawn as layered feathered glow (aura + body
// + soft core), smooth-curved between samples, with an organic wandering
// base so it is never a perfect geometric circle. Screen-blended.

import { useEffect, useRef } from 'react'
import { ensureMic, sampleAudio, getFreq, getBands } from './audioAnalyser'

interface Props {
  radius?: number
  amplitude?: number
  color?: string
}

export default function FrequencyRing({
  radius = 90,
  amplitude = 30,
  color = '#7FCDFF',
}: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)

  useEffect(() => {
    ensureMic()
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const dpr = Math.min(window.devicePixelRatio || 1, 2)
    let W = 0, H = 0
    const resize = () => {
      const r = canvas.getBoundingClientRect()
      W = r.width; H = r.height
      canvas.width = W * dpr
      canvas.height = H * dpr
      ctx.setTransform(dpr, 0, 0, dpr, 0, 0)
    }
    resize()
    const ro = new ResizeObserver(resize)
    ro.observe(canvas)

    const SEG = 96
    const smooth = new Float32Array(SEG)
    let raf = 0
    let running = !document.hidden
    const onVis = () => { running = !document.hidden; if (running) loop() }
    document.addEventListener('visibilitychange', onVis)

    // Build a smooth closed path through the sample points using
    // quadratic curves between midpoints — no hard polygon corners.
    const tracePath = (rOf: (i: number) => number, cx: number, cy: number) => {
      const pts: [number, number][] = []
      for (let i = 0; i < SEG; i++) {
        const a = (i / SEG) * Math.PI * 2 - Math.PI / 2
        const r = rOf(i)
        pts.push([cx + Math.cos(a) * r, cy + Math.sin(a) * r])
      }
      ctx.beginPath()
      ctx.moveTo((pts[0][0] + pts[SEG - 1][0]) / 2, (pts[0][1] + pts[SEG - 1][1]) / 2)
      for (let i = 0; i < SEG; i++) {
        const cur = pts[i]
        const nxt = pts[(i + 1) % SEG]
        const mx = (cur[0] + nxt[0]) / 2
        const my = (cur[1] + nxt[1]) / 2
        ctx.quadraticCurveTo(cur[0], cur[1], mx, my)
      }
      ctx.closePath()
    }

    const loop = () => {
      if (!running) return
      sampleAudio()
      const freq = getFreq()
      const bands = getBands()
      const cx = W / 2, cy = H / 2
      const t = performance.now() / 1000
      ctx.clearRect(0, 0, W, H)
      ctx.globalCompositeOperation = 'lighter'
      ctx.lineCap = 'round'
      ctx.lineJoin = 'round'

      // Per-segment target: organic wandering base (summed sines, never a
      // perfect circle) + frequency energy + calm idle breath.
      for (let i = 0; i < SEG; i++) {
        const half = i < SEG / 2 ? i : SEG - 1 - i
        let v = 0
        if (freq) {
          const bin = 2 + Math.floor((half / (SEG / 2)) * 90)
          v = freq[bin] / 255
        }
        const organic =
          Math.sin(t * 0.6 + i * 0.32) * 0.06 +
          Math.sin(t * 0.37 - i * 0.21) * 0.045 +
          Math.sin(t * 0.91 + i * 0.55) * 0.03
        const idle = 0.12 + organic
        const target = Math.max(idle, v * 0.9 + organic * 0.5)
        smooth[i] += (target - smooth[i]) * 0.3
      }

      const rOf = (i: number) => radius + smooth[i] * amplitude
      const energy = bands.level

      // Layer 1 — wide soft aura (the volumetric body, heavily feathered)
      ctx.shadowBlur = 26
      ctx.shadowColor = color
      ctx.strokeStyle = color
      ctx.globalAlpha = 0.10 + energy * 0.18
      ctx.lineWidth = 16
      tracePath(rOf, cx, cy); ctx.stroke()

      // Layer 2 — mid glow body
      ctx.shadowBlur = 14
      ctx.globalAlpha = 0.22 + energy * 0.28
      ctx.lineWidth = 6
      tracePath(rOf, cx, cy); ctx.stroke()

      // Layer 3 — soft bright core thread
      ctx.shadowBlur = 8
      ctx.shadowColor = '#CFE9FF'
      ctx.strokeStyle = '#DDF1FF'
      ctx.globalAlpha = 0.5 + energy * 0.4
      ctx.lineWidth = 1.6
      tracePath(rOf, cx, cy); ctx.stroke()

      // A second, slower inner membrane for depth (offset phase)
      ctx.shadowBlur = 18
      ctx.shadowColor = color
      ctx.strokeStyle = color
      ctx.globalAlpha = 0.08 + energy * 0.12
      ctx.lineWidth = 10
      tracePath(i => radius * 0.62 + smooth[(i + 12) % SEG] * amplitude * 0.5, cx, cy)
      ctx.stroke()

      ctx.shadowBlur = 0
      ctx.globalAlpha = 1
      ctx.globalCompositeOperation = 'source-over'
      raf = requestAnimationFrame(loop)
    }
    raf = requestAnimationFrame(loop)

    return () => {
      cancelAnimationFrame(raf)
      ro.disconnect()
      document.removeEventListener('visibilitychange', onVis)
    }
  }, [radius, amplitude, color])

  return (
    <canvas
      ref={canvasRef}
      style={{
        position: 'absolute', inset: 0, width: '100%', height: '100%',
        pointerEvents: 'none', mixBlendMode: 'screen',
      }}
    />
  )
}
