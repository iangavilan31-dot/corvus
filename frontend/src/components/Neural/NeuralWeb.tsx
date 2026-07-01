import { useEffect, useRef } from 'react'
import { NeuralNode } from '../../types/corvus'

interface Props {
  nodes: NeuralNode[]
}

const NODE_COLORS: Record<string, string> = {
  memory:       '#FFB800',
  object:       '#00FF88',
  activity:     '#FF8C00',
  conversation: '#FF6B00',
  insight:      '#FF3355',
}

interface RenderNode {
  x: number
  y: number
  vx: number
  vy: number
  node: NeuralNode
  radius: number
  pulse: number
  pulseSpeed: number
}

export function NeuralWeb({ nodes }: Props) {
  const canvasRef    = useRef<HTMLCanvasElement>(null)
  const renderNodes  = useRef<RenderNode[]>([])
  const nodeMap      = useRef<Map<string, RenderNode>>(new Map())
  const animRef      = useRef<number>()
  const nodesRef     = useRef(nodes)

  // Sync render nodes only when the nodes prop changes — not every frame
  useEffect(() => {
    nodesRef.current = nodes
    const canvas = canvasRef.current
    if (!canvas) return

    const existingIds = new Set(renderNodes.current.map(r => r.node.id))
    const incomingIds = new Set(nodes.map(n => n.id))

    // Add new nodes
    for (const node of nodes) {
      if (!existingIds.has(node.id)) {
        const rn: RenderNode = {
          x: Math.random() * canvas.width,
          y: Math.random() * canvas.height,
          vx: (Math.random() - 0.5) * 0.3,
          vy: (Math.random() - 0.5) * 0.3,
          node,
          radius: 3 + node.weight * 4,
          pulse: Math.random() * Math.PI * 2,
          pulseSpeed: 0.02 + Math.random() * 0.02,
        }
        renderNodes.current.push(rn)
        nodeMap.current.set(node.id, rn)
      } else {
        // Update weight/radius for existing node
        const rn = nodeMap.current.get(node.id)
        if (rn) {
          rn.node = node
          rn.radius = 3 + node.weight * 4
        }
      }
    }

    // Remove departed nodes
    renderNodes.current = renderNodes.current.filter(r => incomingIds.has(r.node.id))
    nodeMap.current = new Map(renderNodes.current.map(r => [r.node.id, r]))
  }, [nodes])

  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return
    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const resize = () => {
      canvas.width  = canvas.offsetWidth
      canvas.height = canvas.offsetHeight
    }
    resize()
    window.addEventListener('resize', resize)

    const draw = () => {
      const W = canvas.width
      const H = canvas.height
      ctx.clearRect(0, 0, W, H)

      // Dim trail
      ctx.fillStyle = 'rgba(0, 5, 10, 0.3)'
      ctx.fillRect(0, 0, W, H)

      const rns = renderNodes.current

      // Physics update
      for (const rn of rns) {
        rn.x += rn.vx
        rn.y += rn.vy
        if (rn.x < 0 || rn.x > W) rn.vx *= -1
        if (rn.y < 0 || rn.y > H) rn.vy *= -1
        rn.x = Math.max(0, Math.min(W, rn.x))
        rn.y = Math.max(0, Math.min(H, rn.y))
        rn.pulse += rn.pulseSpeed
      }

      // Connections — O(1) lookup via nodeMap, distSq avoids sqrt
      const map = nodeMap.current
      ctx.lineWidth = 0.5
      const CONN_DIST_SQ = 180 * 180
      for (const rn of rns) {
        for (const connId of rn.node.connections) {
          const target = map.get(connId)
          if (!target) continue
          const dx = rn.x - target.x
          const dy = rn.y - target.y
          const distSq = dx * dx + dy * dy
          if (distSq > CONN_DIST_SQ) continue
          const alpha = (1 - Math.sqrt(distSq) / 180) * 0.3
          ctx.beginPath()
          ctx.moveTo(rn.x, rn.y)
          ctx.lineTo(target.x, target.y)
          ctx.strokeStyle = `rgba(255, 184, 0, ${alpha})`
          ctx.stroke()
        }
      }

      // Nodes — no shadowBlur (expensive), use two-pass glow instead
      for (const rn of rns) {
        const color = NODE_COLORS[rn.node.type] ?? '#FFB800'
        const pulseFactor = 0.8 + Math.sin(rn.pulse) * 0.2
        const r = rn.radius * pulseFactor

        // Outer glow (cheap: larger transparent circle)
        ctx.beginPath()
        ctx.arc(rn.x, rn.y, r * 2.5, 0, Math.PI * 2)
        ctx.fillStyle = `${color}22`  // hex+alpha: 13% opacity
        ctx.fill()

        // Core dot
        ctx.beginPath()
        ctx.arc(rn.x, rn.y, r, 0, Math.PI * 2)
        ctx.fillStyle = `${color}D9`  // hex+alpha: 85% opacity
        ctx.fill()
      }

      animRef.current = requestAnimationFrame(draw)
    }

    animRef.current = requestAnimationFrame(draw)
    return () => {
      cancelAnimationFrame(animRef.current!)
      window.removeEventListener('resize', resize)
    }
  }, [])

  return (
    <canvas
      ref={canvasRef}
      className="neural-canvas"
      style={{ width: '100%', height: '100%' }}
    />
  )
}
