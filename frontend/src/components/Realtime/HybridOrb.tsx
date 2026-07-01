// HybridOrb — a small transparent-background R3F canvas containing only the
// audio-reactive core + a soft additive glow. It is positioned absolutely over
// the spot in the static reference image where the light source already is,
// and screen-blended so it reads as the image's own orb come alive.
//
// This gives cinematic image fidelity (the backdrop is the real artwork) PLUS
// genuine real-time voice reactivity (this canvas distorts to the mic).

import { Suspense, useMemo, useRef } from 'react'
import { Canvas, useFrame } from '@react-three/fiber'
import { EffectComposer, Bloom } from '@react-three/postprocessing'
import { KernelSize } from 'postprocessing'
import * as THREE from 'three'
import AudioReactiveCore from './AudioReactiveCore'

// Soft radial glow texture (shared)
const GLOW = (() => {
  if (typeof document === 'undefined') return null
  const s = 256
  const c = document.createElement('canvas')
  c.width = s; c.height = s
  const x = c.getContext('2d')!
  const g = x.createRadialGradient(s/2, s/2, 0, s/2, s/2, s/2)
  g.addColorStop(0,    'rgba(255,255,255,0.9)')
  g.addColorStop(0.25, 'rgba(170,220,255,0.45)')
  g.addColorStop(0.55, 'rgba(90,170,255,0.12)')
  g.addColorStop(1,    'rgba(0,0,0,0)')
  x.fillStyle = g
  x.fillRect(0, 0, s, s)
  const t = new THREE.CanvasTexture(c)
  t.needsUpdate = true
  return t
})()

function GlowHalo({ scale = 5 }: { scale?: number }) {
  const ref = useRef<THREE.Sprite>(null)
  useFrame(({ clock }) => {
    if (ref.current) {
      const s = scale * (1 + Math.sin(clock.elapsedTime * 1.4) * 0.05)
      ref.current.scale.set(s, s, 1)
    }
  })
  return (
    <sprite ref={ref} scale={[scale, scale, 1]}>
      <spriteMaterial
        map={GLOW || undefined}
        transparent
        opacity={0.3}
        depthWrite={false}
        blending={THREE.AdditiveBlending}
      />
    </sprite>
  )
}

interface Props {
  /** Diameter of the orb mesh */
  coreScale?: number
  /** Glow halo size */
  glowScale?: number
}

export default function HybridOrb({ coreScale = 0.9, glowScale = 5 }: Props) {
  return (
    <Canvas
      gl={{ antialias: true, alpha: true, premultipliedAlpha: false }}
      dpr={[1, 2]}
      camera={{ position: [0, 0, 5], fov: 45 }}
      style={{ width: '100%', height: '100%', background: 'transparent' }}
    >
      <Suspense fallback={null}>
        <GlowHalo scale={glowScale} />
        <AudioReactiveCore scale={coreScale} colorA="#1C4E86" colorB="#DDF1FF" detail={4} />
        <EffectComposer multisampling={4}>
          <Bloom
            mipmapBlur
            intensity={0.4}
            luminanceThreshold={0.6}
            luminanceSmoothing={0.15}
            kernelSize={KernelSize.SMALL}
          />
        </EffectComposer>
      </Suspense>
    </Canvas>
  )
}
