// GlowBreathe — a full-screen edge vignette/glow whose intensity signals
// CORVUS's state without any UI clutter:
//   idle      -> dim, very slow breath
//   listening -> brighter, steady, subtly lifts with your voice level
//   thinking  -> medium, slow rhythmic pulse
// Pure CSS + one rAF for the voice-level lift. Screen-blended at the edges
// so it reads as ambient room energy, never a visible border.

import { useEffect, useRef } from 'react'
import { sampleAudio, getBands } from './audioAnalyser'

type CorvusState = 'idle' | 'bloom' | 'brain'

export default function GlowBreathe({ state }: { state: CorvusState }) {
  const ref = useRef<HTMLDivElement>(null)

  useEffect(() => {
    let raf = 0
    let running = !document.hidden
    const onVis = () => { running = !document.hidden; if (running) tick() }
    document.addEventListener('visibilitychange', onVis)

    // Base intensity per state; voice level adds a live lift while listening.
    const baseFor = (s: CorvusState) =>
      s === 'idle' ? 0.16 : s === 'bloom' ? 0.40 : 0.30

    let cur = baseFor(state)

    const tick = () => {
      if (!running) return
      sampleAudio()
      const lvl = getBands().level
      const t = performance.now() / 1000
      const base = baseFor(state)
      // Slow breath; faster rhythmic pulse while "thinking" (brain)
      const breath = state === 'brain'
        ? Math.sin(t * 1.4) * 0.10
        : Math.sin(t * 0.5) * 0.06
      const voiceLift = state === 'bloom' ? lvl * 0.5 : lvl * 0.15
      const target = base + breath + voiceLift
      cur += (target - cur) * 0.12
      if (ref.current) ref.current.style.opacity = String(Math.max(0, cur))
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(raf)
      document.removeEventListener('visibilitychange', onVis)
    }
  }, [state])

  return (
    <div
      ref={ref}
      style={{
        position: 'fixed', inset: 0, zIndex: 4, pointerEvents: 'none',
        mixBlendMode: 'screen',
        opacity: 0.16,
        background: `
          radial-gradient(ellipse 120% 80% at 50% 50%, transparent 55%, rgba(40,120,200,0.22) 88%, rgba(60,150,230,0.4) 100%)
        `,
        transition: 'none',
      }}
    />
  )
}
