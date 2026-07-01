// EnvVoice — environmental voice feedback. Static gradient layer; only the
// opacity is animated (compositor-only, no per-frame repaint). The room's
// edges quietly cohere while you speak, decay when you stop.

import { useEffect, useRef } from 'react'

export default function EnvVoice() {
  const ref = useRef<HTMLDivElement>(null)
  const energy = useRef(0)
  const lastVoice = useRef(0)
  const lastApplied = useRef(-1)

  useEffect(() => {
    const onWs = (e: Event) => {
      const m = (e as CustomEvent).detail
      if (!m || m.type !== 'transcript') return
      const t: string = (m.data?.text ?? '').trim()
      if (!t) return
      const words = t.split(/\s+/).length
      energy.current = Math.min(1, energy.current + Math.min(0.4, 0.08 + words * 0.012))
      lastVoice.current = performance.now()
    }
    window.addEventListener('corvus_ws', onWs)

    let raf = 0
    let frame = 0
    const tick = () => {
      // Throttle to ~20fps — env feedback doesn't need 60.
      frame++
      if (frame % 3 === 0) {
        const dt = performance.now() - lastVoice.current
        const decay = dt < 250 ? 0.96 : 0.86
        energy.current *= decay
        if (energy.current < 0.004) energy.current = 0

        const op = Math.round(energy.current * 100) / 100
        if (op !== lastApplied.current && ref.current) {
          ref.current.style.opacity = String(op)
          lastApplied.current = op
        }
      }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => {
      window.removeEventListener('corvus_ws', onWs)
      cancelAnimationFrame(raf)
    }
  }, [])

  return (
    <div ref={ref} style={{
      position: 'fixed', inset: 0, zIndex: 2,
      pointerEvents: 'none',
      opacity: 0,
      willChange: 'opacity',
      background:
        'radial-gradient(ellipse at 50% 100%, rgba(240,225,200,0.10) 0%, rgba(0,0,0,0) 38%),' +
        'radial-gradient(ellipse at 50% 50%, rgba(0,0,0,0) 62%, rgba(220,225,232,0.08) 100%)',
    }} />
  )
}
