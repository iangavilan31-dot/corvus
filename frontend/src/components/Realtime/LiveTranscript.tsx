// LiveTranscript — the current utterance, shown INSTANTLY (no per-word
// stagger), updates as the browser STT streams interim results. Fades out
// a couple seconds after you stop. Snappy.

import { useEffect, useRef, useState } from 'react'

export default function LiveTranscript() {
  const [text, setText] = useState('')
  const clearTimer = useRef<number | null>(null)

  useEffect(() => {
    const handler = (e: Event) => {
      const msg = (e as CustomEvent).detail
      if (!msg || msg.type !== 'transcript') return
      const t: string = (msg.data?.text ?? '').trim()
      if (!t) return

      setText(t.split(/\s+/).slice(-14).join(' '))   // keep the line short
      if (clearTimer.current) window.clearTimeout(clearTimer.current)
      clearTimer.current = window.setTimeout(() => setText(''), 2500)
    }
    window.addEventListener('corvus_ws', handler)
    return () => {
      window.removeEventListener('corvus_ws', handler)
      if (clearTimer.current) window.clearTimeout(clearTimer.current)
    }
  }, [])

  return (
    <div style={{
      position: 'absolute', left: 0, right: 0, bottom: '24%',
      textAlign: 'center', padding: '0 14%',
      zIndex: 6, pointerEvents: 'none',
      fontFamily: "-apple-system, 'Inter', 'Segoe UI', system-ui, sans-serif",
      fontSize: 17, letterSpacing: 0.3, fontWeight: 420,
      color: 'rgba(245,245,247,0.92)',
      textShadow: '0 1px 18px rgba(0,0,0,0.55)',
      opacity: text ? 1 : 0,
      transition: 'opacity .12s ease',
    }}>{text}</div>
  )
}
