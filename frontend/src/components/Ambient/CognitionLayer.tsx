import { useEffect, useRef } from 'react'

interface Props {
  state: string
  messages: Array<{ role: string; content: string }>
}

interface CognitionNode {
  x: number
  y: number
  phase: number
  label: string
}

interface Packet {
  edgeFrom: number
  edgeTo: number
  progress: number   // 0 → 1
  speed: number
}

interface Reticle {
  x: number
  y: number
  outerAngle: number
  innerAngle: number
  scale: number
}

interface ScanLine {
  y: number
  speed: number
  opacity: number
}

const IDLE_STATES = new Set(['idle', 'offline'])

const STOP_WORDS = new Set([
  'the','a','an','is','are','was','were','be','been','being','have','has','had',
  'do','does','did','will','would','could','should','may','might','shall','can',
  'to','of','in','on','at','by','for','with','from','as','that','this','it','i',
  'you','he','she','we','they','and','or','but','not','what','how','when','where',
])

function getConceptWords(messages: Array<{ role: string; content: string }>): string[] {
  const stopWords = STOP_WORDS
  const userMessages = messages.filter(m => m.role === 'user').slice(-3)
  const words = userMessages
    .flatMap(m => m.content.split(/\s+/))
    .map(w => w.replace(/[^a-zA-Z]/g, '').toLowerCase())
    .filter(w => w.length > 3 && !stopWords.has(w))
  // Unique, up to 8
  return [...new Set(words)].slice(0, 8)
}

function scatterNodes(count: number, w: number, h: number, concepts: string[]): CognitionNode[] {
  return Array.from({ length: count }, (_, i) => ({
    x: 80 + Math.random() * (w - 160),
    y: 80 + Math.random() * (h - 160),
    phase: (i / count) * Math.PI * 2,
    label: concepts[i] ?? '',
  }))
}

export function CognitionLayer({ state, messages }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const animRef = useRef<number>()
  const lastFrameRef = useRef<number>(0)

  // Processing state refs
  const cognitionNodesRef = useRef<CognitionNode[]>([])
  const packetsRef = useRef<Packet[]>([])
  const lastPacketRef = useRef<number>(0)
  const conceptsRef = useRef<string[]>([])

  // Analyzing state refs
  const reticlesRef = useRef<Reticle[]>([])
  const scanLinesRef = useRef<ScanLine[]>([])
  const flickerRef = useRef<number>(0)

  const stateRef = useRef(state)
  stateRef.current = state
  const messagesRef = useRef(messages)
  messagesRef.current = messages

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const resize = () => {
      canvas.width = canvas.offsetWidth
      canvas.height = canvas.offsetHeight
      initState(canvas.width, canvas.height)
    }

    function initState(w: number, h: number) {
      // Init processing nodes
      conceptsRef.current = getConceptWords(messagesRef.current)
      const nodeCount = 6 + Math.floor(Math.random() * 5)  // 6–10
      cognitionNodesRef.current = scatterNodes(nodeCount, w, h, conceptsRef.current)
      packetsRef.current = []

      // Init reticles for analyzing
      reticlesRef.current = [
        { x: w * 0.22, y: h * 0.28, outerAngle: 0, innerAngle: 0, scale: 1.0 },
        { x: w * 0.75, y: h * 0.22, outerAngle: 0, innerAngle: 0, scale: 0.75 },
        { x: w * 0.60, y: h * 0.70, outerAngle: 0, innerAngle: 0, scale: 0.85 },
        { x: w * 0.18, y: h * 0.72, outerAngle: 0, innerAngle: 0, scale: 0.65 },
      ]

      // Init scan lines for analyzing
      scanLinesRef.current = [
        { y: h * 0.25, speed: 0.4, opacity: 0.25 },
        { y: h * 0.55, speed: 0.55, opacity: 0.18 },
        { y: h * 0.80, speed: 0.3,  opacity: 0.20 },
      ]
    }

    resize()
    window.addEventListener('resize', resize)

    // ── Main render loop ─────────────────────────────────────────────────────
    const draw = (now: number) => {
      animRef.current = requestAnimationFrame(draw)

      if (document.hidden) return

      const fps = 30
      if (now - lastFrameRef.current < 1000 / fps) return
      lastFrameRef.current = now

      const currentState = stateRef.current
      const w = canvas.width
      const h = canvas.height
      const cx = w / 2

      ctx.clearRect(0, 0, w, h)

      if (IDLE_STATES.has(currentState)) return

      // ── PROCESSING ─────────────────────────────────────────────────────────
      if (currentState === 'processing') {
        const nodes = cognitionNodesRef.current
        if (nodes.length === 0) return

        ctx.save()
        ctx.globalAlpha = 0.35

        // Draw edges — batched by opacity bucket (0.05 increments)
        ctx.lineWidth = 0.8
        const EDGE_DIST_SQ = 300 * 300
        for (let i = 0; i < nodes.length; i++) {
          for (let j = i + 1; j < nodes.length; j++) {
            const dx = nodes[i].x - nodes[j].x
            const dy = nodes[i].y - nodes[j].y
            const distSq = dx * dx + dy * dy
            if (distSq > EDGE_DIST_SQ) continue
            const dist = Math.sqrt(distSq)
            const edgeOpacity = (1 - dist / 300) * 0.25
            ctx.beginPath()
            ctx.moveTo(nodes[i].x, nodes[i].y)
            ctx.lineTo(nodes[j].x, nodes[j].y)
            ctx.strokeStyle = `rgba(0,212,255,${edgeOpacity.toFixed(2)})`
            ctx.stroke()
          }
        }

        // Draw packets traveling along edges
        if (now - lastPacketRef.current > 400 && nodes.length >= 2) {
          lastPacketRef.current = now
          const fromIdx = Math.floor(Math.random() * nodes.length)
          let toIdx = Math.floor(Math.random() * nodes.length)
          while (toIdx === fromIdx) toIdx = Math.floor(Math.random() * nodes.length)
          packetsRef.current.push({ edgeFrom: fromIdx, edgeTo: toIdx, progress: 0, speed: 0.008 + Math.random() * 0.012 })
        }

        const pkts = packetsRef.current
        for (let pi = pkts.length - 1; pi >= 0; pi--) {
          const pkt = pkts[pi]
          pkt.progress += pkt.speed
          if (pkt.progress > 1) { pkts.splice(pi, 1); continue }
          const a = nodes[pkt.edgeFrom]
          const b = nodes[pkt.edgeTo]
          if (!a || !b) { pkts.splice(pi, 1); continue }
          const px = a.x + (b.x - a.x) * pkt.progress
          const py = a.y + (b.y - a.y) * pkt.progress

          ctx.beginPath()
          ctx.arc(px, py, 4, 0, Math.PI * 2)
          ctx.fillStyle = 'rgba(0,255,255,0.5)'
          ctx.fill()

          ctx.beginPath()
          ctx.arc(px, py, 2, 0, Math.PI * 2)
          ctx.fillStyle = 'rgba(255,255,255,0.9)'
          ctx.fill()
        }

        // Draw nodes
        for (const node of nodes) {
          node.phase += 0.025
          const pulse = 0.5 + 0.5 * Math.sin(node.phase)
          const r = 6 + pulse * 4

          // Outer glow
          const grad = ctx.createRadialGradient(node.x, node.y, 0, node.x, node.y, r * 2.5)
          grad.addColorStop(0, `rgba(0,212,255,${0.4 + pulse * 0.3})`)
          grad.addColorStop(1, 'rgba(0,212,255,0)')
          ctx.beginPath()
          ctx.arc(node.x, node.y, r * 2.5, 0, Math.PI * 2)
          ctx.fillStyle = grad
          ctx.fill()

          // Core
          ctx.beginPath()
          ctx.arc(node.x, node.y, r, 0, Math.PI * 2)
          ctx.fillStyle = `rgba(0,212,255,${0.6 + pulse * 0.3})`
          ctx.fill()

          // Label
          if (node.label) {
            ctx.font = '9px "Share Tech Mono", monospace'
            ctx.fillStyle = `rgba(0,212,255,${0.35 + pulse * 0.2})`
            ctx.textAlign = 'center'
            ctx.fillText(node.label.toUpperCase(), node.x, node.y - r * 2.5 - 4)
          }
        }

        ctx.restore()
      }

      // ── ANALYZING ──────────────────────────────────────────────────────────
      else if (currentState === 'analyzing') {
        ctx.save()
        ctx.globalAlpha = 0.6

        // Rotating reticles
        for (const ret of reticlesRef.current) {
          ret.outerAngle += 0.008
          ret.innerAngle -= 0.012

          const outerR = 38 * ret.scale
          const innerR = 22 * ret.scale
          const midR   = 30 * ret.scale

          ctx.save()
          ctx.translate(ret.x, ret.y)

          // Outer ring rotating CW
          ctx.save()
          ctx.rotate(ret.outerAngle)
          ctx.beginPath()
          ctx.arc(0, 0, outerR, 0, Math.PI * 2)
          ctx.strokeStyle = 'rgba(0,102,255,0.55)'
          ctx.lineWidth = 1.2
          ctx.stroke()
          // Tick marks
          for (let t = 0; t < 8; t++) {
            const a = (t / 8) * Math.PI * 2
            ctx.beginPath()
            ctx.moveTo(Math.cos(a) * (outerR - 5), Math.sin(a) * (outerR - 5))
            ctx.lineTo(Math.cos(a) * outerR, Math.sin(a) * outerR)
            ctx.strokeStyle = 'rgba(0,102,255,0.9)'
            ctx.lineWidth = 1.5
            ctx.stroke()
          }
          ctx.restore()

          // Middle ring (static crosshair)
          ctx.beginPath()
          ctx.arc(0, 0, midR, 0, Math.PI * 2)
          ctx.strokeStyle = 'rgba(0,102,255,0.25)'
          ctx.lineWidth = 0.8
          ctx.stroke()

          // Inner ring rotating CCW
          ctx.save()
          ctx.rotate(ret.innerAngle)
          ctx.beginPath()
          ctx.arc(0, 0, innerR, 0, Math.PI * 2)
          ctx.strokeStyle = 'rgba(0,102,255,0.7)'
          ctx.lineWidth = 1
          ctx.stroke()
          // 4 inner ticks
          for (let t = 0; t < 4; t++) {
            const a = (t / 4) * Math.PI * 2
            ctx.beginPath()
            ctx.moveTo(Math.cos(a) * (innerR - 4), Math.sin(a) * (innerR - 4))
            ctx.lineTo(Math.cos(a) * innerR, Math.sin(a) * innerR)
            ctx.strokeStyle = 'rgba(0,102,255,1.0)'
            ctx.lineWidth = 1.5
            ctx.stroke()
          }
          ctx.restore()

          // Center dot
          ctx.beginPath()
          ctx.arc(0, 0, 2.5, 0, Math.PI * 2)
          ctx.fillStyle = 'rgba(0,102,255,0.9)'
          ctx.fill()

          // Crosshair lines
          ctx.strokeStyle = 'rgba(0,102,255,0.35)'
          ctx.lineWidth = 0.8
          ctx.beginPath(); ctx.moveTo(-outerR, 0); ctx.lineTo(outerR, 0); ctx.stroke()
          ctx.beginPath(); ctx.moveTo(0, -outerR); ctx.lineTo(0, outerR); ctx.stroke()

          ctx.restore()
        }

        // DATA PROCESSING flicker text
        flickerRef.current += 0.07
        const flicker = 0.4 + 0.3 * Math.sin(flickerRef.current * 7.3) * Math.sin(flickerRef.current * 3.1)
        ctx.font = '11px "Share Tech Mono", monospace'
        ctx.fillStyle = `rgba(0,102,255,${flicker})`
        ctx.textAlign = 'center'
        ctx.fillText('DATA PROCESSING', cx, h * 0.92)

        // Scan lines
        for (const sl of scanLinesRef.current) {
          sl.y += sl.speed
          if (sl.y > h) sl.y = 0
          ctx.beginPath()
          ctx.moveTo(0, sl.y)
          ctx.lineTo(w, sl.y)
          ctx.strokeStyle = `rgba(0,102,255,${sl.opacity})`
          ctx.lineWidth = 1
          ctx.stroke()
        }

        ctx.restore()
      }

      // ── LISTENING ─────────────────────────────────────────────────────────
      else if (currentState === 'listening') {
        ctx.save()

        const ringCount = 5
        const t = now * 0.001
        for (let i = 0; i < ringCount; i++) {
          const phase = (t * 0.5 + i * (1 / ringCount)) % 1
          const radius = phase * 220
          const alpha = (1 - phase) * 0.5

          ctx.beginPath()
          ctx.arc(cx, h - 40, radius, 0, Math.PI * 2)
          ctx.strokeStyle = `rgba(0,255,136,${alpha})`
          ctx.lineWidth = 1.5
          ctx.stroke()
        }

        ctx.restore()
      }

      // ── SPEAKING ──────────────────────────────────────────────────────────
      else if (currentState === 'speaking') {
        ctx.save()
        ctx.globalAlpha = 0.3

        const barCount = 40
        const barWidth = w / barCount
        const maxBarH = h * 0.12
        const baseY = h - 20
        const t = now * 0.001

        for (let i = 0; i < barCount; i++) {
          const phase1 = i * 0.25 + t * 3.5
          const phase2 = i * 0.4  + t * 5.1
          const phase3 = i * 0.15 + t * 2.3
          const amp = (Math.sin(phase1) * 0.5 + Math.sin(phase2) * 0.3 + Math.sin(phase3) * 0.2)
          const barH = Math.abs(amp) * maxBarH + 2
          const bx = i * barWidth
          // Flat color — avoids 40 gradient allocations/frame
          ctx.fillStyle = `rgba(255,107,0,${0.3 + Math.abs(amp) * 0.5})`
          ctx.fillRect(bx + 1, baseY - barH, barWidth - 2, barH)
        }

        ctx.restore()
      }
    }

    animRef.current = requestAnimationFrame(draw)

    return () => {
      if (animRef.current) cancelAnimationFrame(animRef.current)
      window.removeEventListener('resize', resize)
    }
  }, [])

  // Re-init cognition nodes when switching into processing with new messages
  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas || state !== 'processing') return
    conceptsRef.current = getConceptWords(messages)
    const nodeCount = 6 + Math.floor(Math.random() * 5)
    cognitionNodesRef.current = scatterNodes(nodeCount, canvas.width, canvas.height, conceptsRef.current)
    packetsRef.current = []
  }, [state, messages])

  if (IDLE_STATES.has(state)) return null

  return (
    <canvas
      ref={canvasRef}
      style={{
        position: 'fixed',
        inset: 0,
        width: '100%',
        height: '100%',
        zIndex: 8,
        pointerEvents: 'none',
        background: 'transparent',
      }}
    />
  )
}
