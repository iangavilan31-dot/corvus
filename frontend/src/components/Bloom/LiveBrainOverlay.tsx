// Optional procedural neural layer.
// Lazy-imported by CorvusBloom — only loaded if user clicks "LIVE" in BRAIN mode.
// Renders real Obsidian nodes lightly over the brain image. Pauses when hidden.

import { useEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useFrame } from '@react-three/fiber'
import * as THREE from 'three'

interface RealNode {
  id: string
  label: string
  type: string
  weight: number
  x: number
  y: number
  z: number
  modified_ts?: number
}

interface Props {
  realNodes: RealNode[]
}

const MAX_ACTIVE = 280

function NodeCloud({ nodes }: { nodes: RealNode[] }) {
  const meshRef = useRef<THREE.InstancedMesh>(null)
  const dummy = useMemo(() => new THREE.Object3D(), [])

  const positions = useMemo(() => {
    return nodes.slice(0, MAX_ACTIVE).map((n, i) => {
      // Spread the real notes around an invisible sphere
      const phi = Math.acos(2 * ((i + 0.5) / Math.min(nodes.length, MAX_ACTIVE)) - 1)
      const golden = Math.PI * (3 - Math.sqrt(5))
      const theta = golden * i
      const r = 4.5 + Math.random() * 4
      return new THREE.Vector3(
        r * Math.sin(phi) * Math.cos(theta),
        r * Math.cos(phi),
        r * Math.sin(phi) * Math.sin(theta),
      )
    })
  }, [nodes])

  useFrame(({ clock }) => {
    if (!meshRef.current) return
    const t = clock.elapsedTime
    positions.forEach((p, i) => {
      const pulse = 1 + Math.sin(t * 1.6 + i * 0.4) * 0.25
      dummy.position.copy(p)
      dummy.scale.setScalar(0.06 * pulse)
      dummy.updateMatrix()
      meshRef.current!.setMatrixAt(i, dummy.matrix)
    })
    meshRef.current.instanceMatrix.needsUpdate = true
  })

  return (
    <instancedMesh ref={meshRef} args={[undefined, undefined, positions.length || 1]}>
      <sphereGeometry args={[1, 8, 8]} />
      <meshBasicMaterial color="#9FE0FF" transparent opacity={0.85} />
    </instancedMesh>
  )
}

function EdgeWeb({ nodes }: { nodes: RealNode[] }) {
  // Light line web between nearest pairs of real nodes — capped at ~1.5x node count
  const linePos = useMemo(() => {
    const positions: number[] = []
    const sample = nodes.slice(0, MAX_ACTIVE)
    const points: THREE.Vector3[] = sample.map((_, i) => {
      const phi = Math.acos(2 * ((i + 0.5) / sample.length) - 1)
      const golden = Math.PI * (3 - Math.sqrt(5))
      const theta = golden * i
      const r = 4.5 + Math.random() * 4
      return new THREE.Vector3(
        r * Math.sin(phi) * Math.cos(theta),
        r * Math.cos(phi),
        r * Math.sin(phi) * Math.sin(theta),
      )
    })
    // Connect every 4th node to its 1-2 nearest neighbours
    for (let i = 0; i < points.length; i += 3) {
      let best = -1, bestD = Infinity
      for (let j = 0; j < points.length; j++) {
        if (i === j) continue
        const d = points[i].distanceTo(points[j])
        if (d < bestD) { bestD = d; best = j }
      }
      if (best >= 0) {
        positions.push(points[i].x, points[i].y, points[i].z)
        positions.push(points[best].x, points[best].y, points[best].z)
      }
    }
    return new Float32Array(positions)
  }, [nodes])

  if (linePos.length === 0) return null

  return (
    <lineSegments>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[linePos, 3]} />
      </bufferGeometry>
      <lineBasicMaterial color="#5CC0FF" transparent opacity={0.35} />
    </lineSegments>
  )
}

export default function LiveBrainOverlay({ realNodes }: Props) {
  const [visible, setVisible] = useState(true)
  useEffect(() => {
    const onVis = () => setVisible(!document.hidden)
    document.addEventListener('visibilitychange', onVis)
    onVis()
    return () => document.removeEventListener('visibilitychange', onVis)
  }, [])

  return (
    <Canvas
      gl={{ antialias: true, alpha: true, powerPreference: 'low-power' }}
      dpr={[1, 1.5]}
      camera={{ position: [0, 0, 14], fov: 50 }}
      style={{ width: '100%', height: '100%', background: 'transparent' }}
      frameloop={visible ? 'always' : 'never'}
    >
      <NodeCloud nodes={realNodes} />
      <EdgeWeb nodes={realNodes} />
    </Canvas>
  )
}
