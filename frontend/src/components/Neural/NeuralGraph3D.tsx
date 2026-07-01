/**
 * CORVUS 3D Neural Memory Graph
 *
 * Real-time semantic knowledge constellation rendered with Three.js/WebGL.
 * Nodes represent concepts, conversations, files, people, workflows.
 * Edges pulse to show active associative links.
 *
 * Controls: mouse drag = rotate, scroll = zoom, click node = isolate cluster
 */
import { useEffect, useRef, useState, useCallback } from 'react'
import * as THREE from 'three'

interface GraphNode {
  id: string
  label: string
  type: string
  weight: number
  connections: string[]
  timestamp?: string
}

interface Props {
  nodes: GraphNode[]
  onNodeClick?: (node: GraphNode) => void
  isolated?: string | null   // node id to isolate
  height?: number
}

const TYPE_COLOR: Record<string, number> = {
  conversation: 0x00D4FF,
  object:       0x00FF88,
  activity:     0xFF6B00,
  memory:       0xA855F7,
  concept:      0xFFD700,
  code:         0xFF4499,
  default:      0x4488AA,
}

const TYPE_SIZE: Record<string, number> = {
  conversation: 0.18,
  concept:      0.22,
  activity:     0.14,
  object:       0.12,
  memory:       0.20,
  code:         0.16,
  default:      0.13,
}

function positionNodes(nodes: GraphNode[]): Map<string, THREE.Vector3> {
  const positions = new Map<string, THREE.Vector3>()
  const R = 4.5
  nodes.forEach((n, i) => {
    const phi   = Math.acos(-1 + (2 * i) / nodes.length)
    const theta = Math.sqrt(nodes.length * Math.PI) * phi
    const r = R * (0.6 + 0.4 * n.weight)
    positions.set(n.id, new THREE.Vector3(
      r * Math.sin(phi) * Math.cos(theta),
      r * Math.sin(phi) * Math.sin(theta),
      r * Math.cos(phi),
    ))
  })
  return positions
}

export default function NeuralGraph3D({ nodes, onNodeClick, isolated, height = 400 }: Props) {
  const mountRef = useRef<HTMLDivElement>(null)
  const sceneRef = useRef<THREE.Scene | null>(null)
  const cameraRef = useRef<THREE.PerspectiveCamera | null>(null)
  const rendererRef = useRef<THREE.WebGLRenderer | null>(null)
  const meshMapRef = useRef<Map<string, THREE.Mesh>>(new Map())
  const lineGroupRef = useRef<THREE.Group | null>(null)
  const rafRef = useRef<number>(0)
  const isDragging = useRef(false)
  const prevMouse = useRef({ x: 0, y: 0 })
  const rotGroup = useRef<THREE.Group | null>(null)
  const positionsRef = useRef<Map<string, THREE.Vector3>>(new Map())
  const [hovered, setHovered] = useState<string | null>(null)

  // ── Init Three.js scene ────────────────────────────────────────────────────
  useEffect(() => {
    if (!mountRef.current) return
    const W = mountRef.current.clientWidth
    const H = height

    const scene = new THREE.Scene()
    scene.background = new THREE.Color(0x000508)
    scene.fog = new THREE.FogExp2(0x000508, 0.06)
    sceneRef.current = scene

    const camera = new THREE.PerspectiveCamera(60, W / H, 0.1, 100)
    camera.position.set(0, 0, 14)
    cameraRef.current = camera

    const renderer = new THREE.WebGLRenderer({ antialias: true, alpha: true })
    renderer.setSize(W, H)
    renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
    mountRef.current.appendChild(renderer.domElement)
    rendererRef.current = renderer

    // Ambient + point lights
    scene.add(new THREE.AmbientLight(0x001830, 0.8))
    const pl = new THREE.PointLight(0x00D4FF, 1.2, 30)
    pl.position.set(0, 8, 0)
    scene.add(pl)

    // Grid helper (faint)
    const grid = new THREE.GridHelper(20, 20, 0x001830, 0x001830)
    grid.position.y = -6
    scene.add(grid)

    // Rotation group — all nodes/edges go here for smooth orbit
    const rg = new THREE.Group()
    scene.add(rg)
    rotGroup.current = rg
    lineGroupRef.current = new THREE.Group()
    rg.add(lineGroupRef.current)

    // Animate
    const clock = new THREE.Clock()
    const animate = () => {
      rafRef.current = requestAnimationFrame(animate)
      const t = clock.getElapsedTime()
      // Slow auto-rotate when not dragging
      if (!isDragging.current && rg) {
        rg.rotation.y += 0.0015
      }
      // Pulse node glow
      meshMapRef.current.forEach((mesh, id) => {
        const baseScale = 1.0
        const pulse = 1 + 0.08 * Math.sin(t * 2 + mesh.position.x)
        mesh.scale.setScalar(baseScale * pulse)
        // Highlight isolated / hovered
        const mat = mesh.material as THREE.MeshStandardMaterial
        if (isolated === id || hovered === id) {
          mat.emissiveIntensity = 0.8 + 0.2 * Math.sin(t * 4)
        } else if (isolated && isolated !== id) {
          mat.emissiveIntensity = 0.04
          mat.opacity = 0.2
        } else {
          mat.emissiveIntensity = 0.25
          mat.opacity = 1.0
        }
      })
      renderer.render(scene, camera)
    }
    animate()

    // Resize
    const ro = new ResizeObserver(() => {
      if (!mountRef.current) return
      const w = mountRef.current.clientWidth
      camera.aspect = w / H
      camera.updateProjectionMatrix()
      renderer.setSize(w, H)
    })
    ro.observe(mountRef.current)

    return () => {
      cancelAnimationFrame(rafRef.current)
      ro.disconnect()
      renderer.dispose()
      mountRef.current?.removeChild(renderer.domElement)
    }
  }, [height])

  // ── Rebuild graph on nodes change ─────────────────────────────────────────
  useEffect(() => {
    const rg = rotGroup.current
    const lg = lineGroupRef.current
    if (!rg || !lg || !sceneRef.current) return

    // Remove old meshes
    meshMapRef.current.forEach(m => rg.remove(m))
    meshMapRef.current.clear()
    lg.clear()

    if (!nodes.length) return

    const positions = positionNodes(nodes)
    positionsRef.current = positions
    const nodeMap = new Map(nodes.map(n => [n.id, n]))

    // Create node meshes
    nodes.forEach(n => {
      const color = TYPE_COLOR[n.type] ?? TYPE_COLOR.default
      const size  = (TYPE_SIZE[n.type] ?? TYPE_SIZE.default) * (0.8 + 0.4 * n.weight)
      const geo   = new THREE.SphereGeometry(size, 16, 16)
      const mat   = new THREE.MeshStandardMaterial({
        color,
        emissive: new THREE.Color(color),
        emissiveIntensity: 0.25,
        transparent: true,
        opacity: 1.0,
        roughness: 0.3,
        metalness: 0.6,
      })
      const mesh = new THREE.Mesh(geo, mat)
      const pos = positions.get(n.id)!
      mesh.position.copy(pos)
      mesh.userData = { id: n.id, node: n }
      rg.add(mesh)
      meshMapRef.current.set(n.id, mesh)

      // Sprite label
      const canvas = document.createElement('canvas')
      canvas.width = 256; canvas.height = 64
      const ctx = canvas.getContext('2d')!
      ctx.fillStyle = '#00D4FF'
      ctx.font = 'bold 20px monospace'
      ctx.fillText(n.label.slice(0, 18), 8, 40)
      const tex = new THREE.CanvasTexture(canvas)
      const spriteMat = new THREE.SpriteMaterial({ map: tex, transparent: true, opacity: 0.7 })
      const sprite = new THREE.Sprite(spriteMat)
      sprite.scale.set(1.2, 0.3, 1)
      sprite.position.copy(pos).addScalar(size + 0.15)
      sprite.position.y += size + 0.2
      rg.add(sprite)
    })

    // Create edges
    nodes.forEach(n => {
      const fromPos = positions.get(n.id)
      if (!fromPos) return
      n.connections.forEach(cid => {
        const toPos = positions.get(cid)
        if (!toPos) return
        const toNode = nodeMap.get(cid)
        const edgeColor = TYPE_COLOR[n.type] ?? TYPE_COLOR.default
        const points = [fromPos.clone(), toPos.clone()]
        const geo = new THREE.BufferGeometry().setFromPoints(points)
        const mat = new THREE.LineBasicMaterial({
          color: edgeColor,
          transparent: true,
          opacity: 0.2,
        })
        lg.add(new THREE.Line(geo, mat))
      })
    })
  }, [nodes])

  // ── Mouse interaction ──────────────────────────────────────────────────────
  const onMouseDown = useCallback((e: React.MouseEvent) => {
    isDragging.current = true
    prevMouse.current = { x: e.clientX, y: e.clientY }
  }, [])

  const onMouseMove = useCallback((e: React.MouseEvent) => {
    if (!isDragging.current || !rotGroup.current) return
    const dx = e.clientX - prevMouse.current.x
    const dy = e.clientY - prevMouse.current.y
    rotGroup.current.rotation.y += dx * 0.008
    rotGroup.current.rotation.x += dy * 0.008
    prevMouse.current = { x: e.clientX, y: e.clientY }
  }, [])

  const onMouseUp = useCallback(() => {
    isDragging.current = false
  }, [])

  const onWheel = useCallback((e: React.WheelEvent) => {
    if (!cameraRef.current) return
    cameraRef.current.position.z = Math.max(4, Math.min(30,
      cameraRef.current.position.z + e.deltaY * 0.015
    ))
  }, [])

  const onClick = useCallback((e: React.MouseEvent) => {
    if (!cameraRef.current || !rendererRef.current || !mountRef.current) return
    const rect = mountRef.current.getBoundingClientRect()
    const mouse = new THREE.Vector2(
      ((e.clientX - rect.left) / rect.width) * 2 - 1,
      -((e.clientY - rect.top) / rect.height) * 2 + 1,
    )
    const raycaster = new THREE.Raycaster()
    raycaster.setFromCamera(mouse, cameraRef.current)
    const meshes = Array.from(meshMapRef.current.values())
    const hits = raycaster.intersectObjects(meshes)
    if (hits.length && onNodeClick) {
      const node = hits[0].object.userData.node as GraphNode
      onNodeClick(node)
    }
  }, [onNodeClick])

  return (
    <div
      ref={mountRef}
      style={{ width: '100%', height, position: 'relative', cursor: isDragging.current ? 'grabbing' : 'grab' }}
      onMouseDown={onMouseDown}
      onMouseMove={onMouseMove}
      onMouseUp={onMouseUp}
      onMouseLeave={onMouseUp}
      onWheel={onWheel}
      onClick={onClick}
    >
      {/* Node count overlay */}
      <div style={{
        position: 'absolute', top: 8, left: 8,
        fontFamily: 'var(--font-mono)', fontSize: 9,
        color: 'rgba(0,212,255,0.4)',
        pointerEvents: 'none',
      }}>
        ◈ {nodes.length} NODES · DRAG TO ROTATE · SCROLL TO ZOOM
      </div>
    </div>
  )
}
