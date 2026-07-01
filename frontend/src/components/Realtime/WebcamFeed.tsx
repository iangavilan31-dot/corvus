// WebcamFeed — small mirrored picture-in-picture self-view, toggled on demand.
// Stream is cleanly stopped when disabled or unmounted.

import { useEffect, useRef } from 'react'

export default function WebcamFeed({ enabled }: { enabled: boolean }) {
  const videoRef = useRef<HTMLVideoElement>(null)

  useEffect(() => {
    if (!enabled) return
    let stream: MediaStream | null = null
    let cancelled = false
    navigator.mediaDevices
      ?.getUserMedia({ video: { width: 640, height: 480 }, audio: false })
      .then(s => {
        if (cancelled) { s.getTracks().forEach(t => t.stop()); return }
        stream = s
        if (videoRef.current) videoRef.current.srcObject = s
      })
      .catch(err => console.warn('[CORVUS] webcam denied', err))
    return () => {
      cancelled = true
      stream?.getTracks().forEach(t => t.stop())
    }
  }, [enabled])

  if (!enabled) return null
  return (
    <div style={{
      position: 'fixed', bottom: 90, right: 36, zIndex: 8,
      width: 240, height: 180,
      border: '1px solid rgba(127,205,255,0.18)',
      boxShadow: '0 0 30px rgba(0,0,0,0.7), 0 0 70px rgba(60,150,230,0.14)',
      pointerEvents: 'none',
      overflow: 'hidden',
    }}>
      <video
        ref={videoRef}
        autoPlay muted playsInline
        style={{
          width: '100%', height: '100%', objectFit: 'cover',
          transform: 'scaleX(-1)', opacity: 0.9,
        }}
      />
    </div>
  )
}
