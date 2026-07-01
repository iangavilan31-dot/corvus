import { useEffect, useRef } from 'react'
import { CorvusState } from '../../types/corvus'

interface Props {
  state: CorvusState
}

export function VoiceWave({ state }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const animRef   = useRef<number>()
  const phaseRef  = useRef(0)
  const stateRef  = useRef(state)
  stateRef.current = state

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    canvas.width  = 200
    canvas.height = 60

    const draw = () => {
      const s   = stateRef.current
      const W   = canvas.width
      const H   = canvas.height
      ctx.clearRect(0, 0, W, H)

      const isActive  = s === 'listening' || s === 'speaking' || s === 'processing'
      const amplitude = isActive ? 20 : 3
      const frequency = s === 'speaking' ? 3 : s === 'listening' ? 2 : 1
      const color     = s === 'listening' ? '#00FF88' : s === 'speaking' ? '#FF6B00' : '#00D4FF'

      phaseRef.current += 0.08

      ctx.strokeStyle = color
      ctx.lineWidth   = 1.5
      // Skip shadowBlur per-bar (extremely expensive). Use a single outer glow pass instead.
      ctx.shadowBlur  = 0

      const bars = 40
      const barW = W / bars
      for (let i = 0; i < bars; i++) {
        const x     = i * barW + barW / 2
        const noise = isActive ? (Math.sin(i * 0.5 + phaseRef.current * 2) * 0.5 + 0.5) : 0.15
        const h     = amplitude * noise * (0.5 + Math.sin(phaseRef.current + i * frequency * 0.3) * 0.5)
        ctx.globalAlpha = 0.3 + noise * 0.7
        ctx.beginPath()
        ctx.moveTo(x, H / 2 - h)
        ctx.lineTo(x, H / 2 + h)
        ctx.stroke()
      }

      // Single cheap glow: one blurred horizontal bar behind everything
      if (isActive) {
        ctx.globalAlpha = 0.12
        ctx.fillStyle   = color
        ctx.fillRect(0, H / 2 - amplitude, W, amplitude * 2)
      }

      ctx.globalAlpha = 1

      animRef.current = requestAnimationFrame(draw)
    }

    animRef.current = requestAnimationFrame(draw)
    return () => cancelAnimationFrame(animRef.current!)
  }, []) // stateRef.current is read inside draw — no need to restart loop on state change

  return (
    <div className="voice-wave">
      <canvas ref={canvasRef} style={{ width: 200, height: 60 }} />
    </div>
  )
}
