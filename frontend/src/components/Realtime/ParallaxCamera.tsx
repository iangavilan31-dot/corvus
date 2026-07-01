// Head-coupled perspective — the "portal" effect (Johnny Lee, Wii head-tracking).
// As you move your head, the camera shifts the opposite way and re-aims at the
// scene centre, making the screen feel like a window into a real 3D space.
// Restrained magnitude + heavy smoothing in faceTracker → calm, never gimmicky.

import { useEffect, useRef } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import * as THREE from 'three'
import { ensureFace, sampleFace, getHead } from './faceTracker'

export default function ParallaxCamera() {
  const { camera } = useThree()
  const base = useRef<THREE.Vector3>(camera.position.clone())
  const lookAt = useRef<THREE.Vector3>(new THREE.Vector3(0, 0, 0))

  useEffect(() => {
    base.current.copy(camera.position)
    ensureFace()
  }, [camera])

  useFrame(() => {
    sampleFace()
    const h = getHead()
    // Subtle: ~0.9 units horizontal / ~0.55 vertical — enough to feel real
    // depth, not so much it makes anyone seasick. Always aim at the origin.
    const ax = h.x * 0.9
    const ay = h.y * 0.55
    camera.position.set(base.current.x + ax, base.current.y + ay, base.current.z)
    camera.lookAt(lookAt.current)
    camera.updateMatrixWorld()
  })
  return null
}
