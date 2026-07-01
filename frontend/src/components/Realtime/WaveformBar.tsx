// WaveformBar — a soft flowing "voice ribbon", NOT hard rectangular bars.
// A smooth mirrored curve through the mic's time-domain data, filled with a
// feathered vertical gradient and a soft glow, tapered to nothing at both
// ends. Reads as living energy, not a bar chart.

import { useEffect, useRef } from 'react'
import { ensureMic, sampleAudio, getWave, getBands } from './audioAnalyser'

interface Props {
  color?: string
}

export default function WaveformBar({ color = '#7FCDFF' }: Props) {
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

    const N = 96
    const smooth = new Float32Array(N)
    let raf = 0
    let running = !document.hidden
    const onVis = () => { running = !document.hidden; if (running) loop() }
    document.addEventListener('visibilitychange', onVis)

    const loop = () => {
      if (!running) return
      sampleAudio()
      const wave = getWave()
      const bands = getBands()
      const t = performance.now() / 1000
      ctx.clearRect(0, 0, W, H)
      ctx.globalCompositeOperation = 'lighter'

      const cy = H / 2
      const span = W * 0.62
      const startX = (W - span) / 2

      for (let i = 0; i < N; i++) {
        let v = 0
        if (wave) {
          const idx = Math.floor((i / N) * wave.length)
          v = Math.abs((wave[idx] - 128) / 128)
        }
        const centerDist = Math.abs(i - N / 2) / (N / 2)
        const envelope = Math.pow(1 - centerDist, 1.1)        // taper the ends
        const idle = (0.05 + Math.sin(t * 1.1 + i * 0.5) * 0.04) * envelope
        const target = Math.max(idle, v * envelope)
        smooth[i] += (target - smooth[i]) * 0.4
      }

      const xOf = (i: number) => startX + (i / (N - 1)) * span
      const ampOf = (i: number) => smooth[i] * H * 0.42

      // Smooth top + bottom edges of the ribbon via quadratic midpoints
      const traceRibbon = (sign: number) => {
        ctx.beginPath()
        ctx.moveTo(startX, cy)
        for (let i = 0; i < N - 1; i++) {
          const x = xOf(i), nx = xOf(i + 1)
          const y = cy - sign * ampOf(i)
          const ny = cy - sign * ampOf(i + 1)
          ctx.quadraticCurveTo(x, y, (x + nx) / 2, (y + ny) / 2)
        }
        ctx.lineTo(startX + span, cy)
      }

      // Filled feathered body (mirror top + bottom into one closed shape)
      const grad = ctx.createLinearGradient(0, cy - H * 0.42, 0, cy + H * 0.42)
      grad.addColorStop(0,   'rgba(127,205,255,0)')
      grad.addColorStop(0.5, 'rgba(150,220,255,0.28)')
      grad.addColorStop(1,   'rgba(127,205,255,0)')
      ctx.beginPath()
      ctx.moveTo(startX, cy)
      for (let i = 0; i < N - 1; i++) {
        const x = xOf(i), nx = xOf(i + 1)
        const y = cy - ampOf(i), ny = cy - ampOf(i + 1)
        ctx.quadraticCurveTo(x, y, (x + nx) / 2, (y + ny) / 2)
      }
      for (let i = N - 1; i > 0; i--) {
        const x = xOf(i), px = xOf(i - 1)
        const y = cy + ampOf(i), py = cy + ampOf(i - 1)
        ctx.quadraticCurveTo(x, y, (x + px) / 2, (y + py) / 2)
      }
      ctx.closePath()
      ctx.fillStyle = grad
      ctx.globalAlpha = 0.7 + bands.level * 0.3
      ctx.fill()

      // Soft bright edge strokes with glow
      ctx.shadowBlur = 12
      ctx.shadowColor = color
      ctx.strokeStyle = '#CFE9FF'
      ctx.lineWidth = 1.4
      ctx.lineCap = 'round'
      ctx.globalAlpha = 0.55 + bands.level * 0.4
      traceRibbon(1);  ctx.stroke()
      traceRibbon(-1); ctx.stroke()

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
  }, [color])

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
