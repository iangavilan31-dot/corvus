import { useEffect, useRef, useMemo } from 'react'
import type { ConversationMessage } from '../../types/corvus'
import { ensureMic, sampleAudio, getWave, micActive } from '../Realtime/audioAnalyser'

interface Props {
  messages: ConversationMessage[]
  state: string
}

// Live oscilloscope fed by the shared mic analyser. Falls back to a calm
// synthetic trace until the mic is granted.
function Waveform({ state }: { state: string }) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const frameRef = useRef(0)
  const tRef = useRef(0)

  useEffect(() => { ensureMic() }, [])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')!

    const resize = () => {
      canvas.width = canvas.offsetWidth
      canvas.height = canvas.offsetHeight
    }
    resize()
    const ro = new ResizeObserver(resize)
    ro.observe(canvas)

    const active = state === 'listening' || state === 'speaking' || state === 'processing'
    const color = state === 'listening' ? '#00FF88' : state === 'speaking' || state === 'processing' ? '#FF9500' : '#00D4FF'

    const draw = () => {
      const W = canvas.width
      const H = canvas.height
      const cy = H / 2
      tRef.current += 0.06

      ctx.clearRect(0, 0, W, H)

      ctx.beginPath()
      ctx.strokeStyle = color + 'AA'
      ctx.lineWidth = 1.5
      ctx.shadowColor = color
      ctx.shadowBlur = 4

      sampleAudio()
      const wave = micActive() ? getWave() : null

      if (wave) {
        // Real-time oscilloscope: downsample the time-domain buffer
        const POINTS = 96
        const step = W / (POINTS - 1)
        const stride = Math.floor(wave.length / POINTS)
        for (let i = 0; i < POINTS; i++) {
          const v = (wave[i * stride] - 128) / 128        // -1..1
          const y = cy + v * cy * 0.92
          const x = i * step
          i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)
        }
      } else {
        const N = 64
        const step = W / N
        for (let i = 0; i < N; i++) {
          const freq = active ? (1 + i * 0.15) : 0.4
          const y = cy - Math.sin(tRef.current + i * freq) * (active ? cy * 0.55 : cy * 0.08)
          const x = i * step
          i === 0 ? ctx.moveTo(x, y) : ctx.lineTo(x, y)
        }
      }
      ctx.stroke()

      frameRef.current = requestAnimationFrame(draw)
    }

    frameRef.current = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(frameRef.current)
      ro.disconnect()
    }
  }, [state])

  return <canvas ref={canvasRef} className="rh-waveform-canvas" />
}

export function RightHUD({ messages, state }: Props) {
  const recent = useMemo(
    () => [...messages].reverse().slice(0, 20),
    [messages],
  )

  return (
    <div className="jarvis-right">
      <div className="rh-section">
        <div className="rh-section-title">AUDIO</div>
        <div className="rh-waveform">
          <Waveform state={state} />
        </div>
      </div>

      <div className="rh-section rh-grow">
        <div className="rh-section-title">DIAGNOSTICS</div>
        <div className="rh-log">
          {recent.length === 0 && (
            <div className="rh-log-empty">No transmissions...</div>
          )}
          {recent.map((m, i) => (
            <div key={i} className={`rh-log-entry rm-${m.role}`}>
              <span className="rh-log-who">{m.role === 'user' ? 'USR' : 'CRV'}</span>
              <span className="rh-log-text">{m.content.slice(0, 120)}{m.content.length > 120 ? '...' : ''}</span>
            </div>
          ))}
        </div>
      </div>
    </div>
  )
}
