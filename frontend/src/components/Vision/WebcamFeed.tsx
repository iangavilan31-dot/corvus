import { useEffect, useRef } from 'react'

// Self-subscribing — no props needed; listens to corvus_ws directly.
// Eliminates frame-rate App re-renders caused by React state updates.

export function WebcamFeed() {
  const imgRef    = useRef<HTMLImageElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const annoRef   = useRef<{ type: string; x: number; y: number; w?: number; h?: number; label?: string; color?: string }[]>([])
  const frameRef  = useRef<string | null>(null)
  const hasFrame  = useRef(false)
  const noFeedRef = useRef<HTMLDivElement>(null)
  const throttle  = useRef(0)

  // Subscribe directly to WS events
  useEffect(() => {
    const handler = (e: Event) => {
      const msg = (e as CustomEvent).detail
      if (msg.type === 'frame') {
        const now = Date.now()
        if (now - throttle.current < 80) return
        throttle.current = now
        frameRef.current = msg.data.image
        if (msg.data.annotations?.length) annoRef.current = msg.data.annotations
        if (imgRef.current) {
          imgRef.current.src = `data:image/jpeg;base64,${msg.data.image}`
        }
        if (!hasFrame.current) {
          hasFrame.current = true
          if (noFeedRef.current) noFeedRef.current.style.display = 'none'
          if (imgRef.current)   imgRef.current.style.display = 'block'
        }
        redrawCanvas()
      }
      if (msg.type === 'camera_status' && !msg.data.available) {
        hasFrame.current = false
        if (noFeedRef.current) noFeedRef.current.style.display = 'flex'
        if (imgRef.current)   imgRef.current.style.display = 'none'
      }
      if (msg.type === 'analysis' && msg.data?.objects) {
        annoRef.current = (msg.data.objects ?? [])
          .filter((o: { position?: unknown }) => o.position)
          .map((o: { position: { x: number; y: number; w?: number; h?: number }; name: string; confidence?: number }) => ({
            type: 'reticle',
            x: o.position.x,
            y: o.position.y,
            w: o.position.w,
            h: o.position.h,
            label: `${o.name} ${Math.round((o.confidence ?? 0.9) * 100)}%`,
            color: '#FFB800',
          }))
        redrawCanvas()
      }
    }
    window.addEventListener('corvus_ws', handler)
    return () => window.removeEventListener('corvus_ws', handler)
  }, [])

  function redrawCanvas() {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return
    canvas.width  = canvas.offsetWidth
    canvas.height = canvas.offsetHeight
    const W = canvas.width
    const H = canvas.height
    ctx.clearRect(0, 0, W, H)
    drawScanCorners(ctx, W, H)
    drawDataStream(ctx, W, H)
    for (const ann of annoRef.current) {
      if (ann.type === 'reticle') drawReticle(ctx, ann, W, H)
    }
  }

  return (
    <div className="vision-container">
      <div ref={noFeedRef} className="no-camera-overlay">
        <div className="hex" style={{ fontFamily: 'monospace', fontSize: 40, color: 'rgba(255,184,0,0.2)' }}>
          ⬡
        </div>
        <p>CAMERA FEED OFFLINE</p>
        <p style={{ fontSize: 9, marginTop: 4 }}>Connect webcam to enable vision</p>
      </div>
      <img
        ref={imgRef}
        className="vision-feed"
        alt="CORVUS Vision Feed"
        style={{ display: 'none' }}
      />
      <canvas ref={canvasRef} className="vision-canvas" />
      <div className="vision-label">
        CAM-01 · 1080P · CORVUS VISION ACTIVE
      </div>
    </div>
  )
}

function drawScanCorners(ctx: CanvasRenderingContext2D, W: number, H: number) {
  const len = 24
  const color = 'rgba(255, 184, 0, 0.6)'
  ctx.strokeStyle = color
  ctx.lineWidth = 1.5

  const corners = [
    [[0, len], [0, 0], [len, 0]],
    [[W - len, 0], [W, 0], [W, len]],
    [[W, H - len], [W, H], [W - len, H]],
    [[len, H], [0, H], [0, H - len]],
  ]
  for (const pts of corners) {
    ctx.beginPath()
    ctx.moveTo(pts[0][0], pts[0][1])
    ctx.lineTo(pts[1][0], pts[1][1])
    ctx.lineTo(pts[2][0], pts[2][1])
    ctx.stroke()
  }

  const cx = W / 2
  const cy = H / 2
  ctx.strokeStyle = 'rgba(255, 184, 0, 0.15)'
  ctx.lineWidth = 0.5
  ctx.setLineDash([4, 8])
  ctx.beginPath(); ctx.moveTo(cx, 0); ctx.lineTo(cx, H); ctx.stroke()
  ctx.beginPath(); ctx.moveTo(0, cy); ctx.lineTo(W, cy); ctx.stroke()
  ctx.setLineDash([])
}

function drawDataStream(ctx: CanvasRenderingContext2D, W: number, H: number) {
  ctx.font = '8px "Share Tech Mono", monospace'
  ctx.fillStyle = 'rgba(255, 184, 0, 0.18)'

  const chars = '0123456789ABCDEF'
  const rows = Math.floor(H / 12)
  for (let i = 0; i < rows; i += 3) {
    const len = Math.floor(Math.random() * 6 + 2)
    let str = ''
    for (let j = 0; j < len; j++) str += chars[Math.floor(Math.random() * chars.length)]
    ctx.fillText(str, 6, i * 12 + 12)
    ctx.fillText(str, W - 6 - ctx.measureText(str).width, i * 12 + 12)
  }
}

function drawReticle(
  ctx: CanvasRenderingContext2D,
  ann: { x: number; y: number; w?: number; h?: number; label?: string; color?: string },
  W: number,
  H: number,
) {
  const cx = ann.x * W
  const cy = ann.y * H
  const rw = (ann.w ?? 0.12) * W
  const rh = (ann.h ?? 0.12) * H
  const r = Math.max(rw, rh) / 2

  ctx.strokeStyle = ann.color ?? '#FFB800'
  ctx.lineWidth = 1
  ctx.shadowBlur = 8
  ctx.shadowColor = ann.color ?? '#FFB800'

  ctx.beginPath()
  ctx.arc(cx, cy, r, 0, Math.PI * 2)
  ctx.stroke()

  const gap = r + 6
  const lineLen = 14
  const crosshairs = [
    [cx, cy - gap, cx, cy - gap - lineLen],
    [cx, cy + gap, cx, cy + gap + lineLen],
    [cx - gap, cy, cx - gap - lineLen, cy],
    [cx + gap, cy, cx + gap + lineLen, cy],
  ]
  for (const [x1, y1, x2, y2] of crosshairs) {
    ctx.beginPath()
    ctx.moveTo(x1, y1)
    ctx.lineTo(x2, y2)
    ctx.stroke()
  }

  ctx.shadowBlur = 0
  ctx.font = '10px "Share Tech Mono", monospace'
  ctx.fillStyle = ann.color ?? '#FFB800'
  if (ann.label) {
    ctx.fillText(ann.label, cx - ctx.measureText(ann.label).width / 2, cy + r + 20)
  }
}
