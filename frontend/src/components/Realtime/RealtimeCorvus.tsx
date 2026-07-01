// RealtimeCorvus — fully procedural, realtime cinematic scenes per state.
//
// No static reference images. Every line, every node, every particle is a
// live 3D element with its own motion. Built on React Three Fiber + custom
// shaders + GPU instancing for performance.
//
// Three scenes:
//   - IdleScene  : volumetric orb floating over a misty animated water plane
//   - BloomScene : dense orbital cage with traveling light + rising particles
//   - BrainScene : 200+ curved neural filaments with signal pulses
//
// Each scene is a separate React component mounted exclusively when active,
// so we never pay for animation the user isn't seeing.

import { Suspense, useEffect, useMemo, useRef, useState } from 'react'
import { Canvas, useFrame, useThree, extend } from '@react-three/fiber'
import * as THREE from 'three'
import { EffectComposer, Bloom, Vignette, Noise } from '@react-three/postprocessing'
import { KernelSize } from 'postprocessing'
import AudioReactiveCore from './AudioReactiveCore'

// ── Types ────────────────────────────────────────────────────────────────────

export type CorvusState = 'idle' | 'bloom' | 'brain'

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

// ── Shared shader: soft glow sprite texture (cached) ─────────────────────────

const GLOW_TEXTURE = (() => {
  if (typeof document === 'undefined') return null
  const size = 256
  const c = document.createElement('canvas')
  c.width = size; c.height = size
  const ctx = c.getContext('2d')!
  const g = ctx.createRadialGradient(size/2, size/2, 0, size/2, size/2, size/2)
  g.addColorStop(0,    'rgba(255,255,255,1)')
  g.addColorStop(0.2,  'rgba(180,225,255,0.7)')
  g.addColorStop(0.5,  'rgba(100,180,255,0.18)')
  g.addColorStop(0.85, 'rgba(40,100,180,0.04)')
  g.addColorStop(1,    'rgba(0,0,0,0)')
  ctx.fillStyle = g
  ctx.fillRect(0, 0, size, size)
  const t = new THREE.CanvasTexture(c)
  t.needsUpdate = true
  return t
})()

function SoftGlow({
  size = 4, color = '#5CC0FF', opacity = 0.6,
  position = [0, 0, 0] as [number, number, number],
}: {
  size?: number; color?: string; opacity?: number;
  position?: [number, number, number];
}) {
  return (
    <sprite position={position} scale={[size, size, 1]}>
      <spriteMaterial
        map={GLOW_TEXTURE || undefined}
        color={color}
        transparent
        opacity={opacity}
        depthWrite={false}
        blending={THREE.AdditiveBlending}
      />
    </sprite>
  )
}

// ── Volumetric orb primitive ─────────────────────────────────────────────────
//
// Layered additive sprites + a small emissive core sphere + a thin halo ring.
// Looks like a living plasma point rather than a hard sphere.

function VolumetricOrb({
  position = [0, 0, 0] as [number, number, number],
  scale = 1,
  intensity = 1,
  hue = '#FFFFFF',
}: { position?: [number, number, number]; scale?: number; intensity?: number; hue?: string }) {
  const coreRef = useRef<THREE.Mesh>(null)
  const haloRef = useRef<THREE.Sprite>(null)
  const ringRef = useRef<THREE.Mesh>(null)

  useFrame(({ clock }) => {
    const t = clock.elapsedTime
    const energy = energyValue.current  // 0..1 from voice events
    if (coreRef.current) {
      const base = 1 + Math.sin(t * 1.6) * 0.07
      const energyBoost = 1 + energy * 0.5
      coreRef.current.scale.setScalar(scale * base * energyBoost)
    }
    if (haloRef.current) {
      const s = scale * 4 * (1 + Math.sin(t * 1.1) * 0.04) * (1 + energy * 0.3)
      haloRef.current.scale.set(s, s, 1)
      ;(haloRef.current.material as THREE.SpriteMaterial).opacity =
        intensity * (0.6 + Math.sin(t * 1.3) * 0.1 + energy * 0.4)
    }
    if (ringRef.current) {
      ringRef.current.rotation.z = t * (0.3 + energy * 0.5)
      ringRef.current.rotation.x = Math.PI / 2 + Math.sin(t * 0.2) * 0.15
    }
  })

  return (
    <group position={position}>
      {/* Far atmospheric glow */}
      <SoftGlow size={scale * 12} color={hue} opacity={0.3 * intensity} />
      <SoftGlow size={scale * 6} color={hue} opacity={0.55 * intensity} />
      {/* Mid halo with breathing */}
      <sprite ref={haloRef} scale={[scale * 4, scale * 4, 1]}>
        <spriteMaterial
          map={GLOW_TEXTURE || undefined}
          color={hue}
          transparent
          opacity={0.7 * intensity}
          depthWrite={false}
          blending={THREE.AdditiveBlending}
        />
      </sprite>
      {/* Corona ring */}
      <mesh ref={ringRef} rotation={[Math.PI / 2, 0, 0]}>
        <ringGeometry args={[scale * 0.95, scale * 1.05, 64]} />
        <meshBasicMaterial
          color={hue}
          transparent
          opacity={0.55 * intensity}
          side={THREE.DoubleSide}
          blending={THREE.AdditiveBlending}
          depthWrite={false}
        />
      </mesh>
      {/* Bright core */}
      <mesh ref={coreRef}>
        <sphereGeometry args={[scale * 0.35, 24, 24]} />
        <meshBasicMaterial color="#FFFFFF" />
      </mesh>
    </group>
  )
}

// ── Procedural plasma core — noise-driven shader sphere that "boils" ─────────
//
// A real-time procedural surface that uses 3D noise to look like swirling
// plasma. Fragment alpha is driven by the noise so it has wisps + gaps,
// making the core feel alive instead of solid.

const PLASMA_VERT = /* glsl */`
  varying vec3 vNormal;
  varying vec3 vWorldPos;
  void main() {
    vNormal = normalize(normalMatrix * normal);
    vec4 worldPos = modelMatrix * vec4(position, 1.0);
    vWorldPos = worldPos.xyz;
    gl_Position = projectionMatrix * viewMatrix * worldPos;
  }
`

const PLASMA_FRAG = /* glsl */`
  precision mediump float;
  varying vec3 vNormal;
  varying vec3 vWorldPos;
  uniform float uTime;
  uniform vec3  uHotColor;
  uniform vec3  uCoolColor;
  uniform float uIntensity;

  // 3D simplex-ish hash + noise
  vec3 hash3(vec3 p) {
    p = vec3(dot(p, vec3(127.1, 311.7, 74.7)),
             dot(p, vec3(269.5, 183.3, 246.1)),
             dot(p, vec3(113.5, 271.9, 124.6)));
    return -1.0 + 2.0 * fract(sin(p) * 43758.5453);
  }
  float noise(vec3 p) {
    vec3 i = floor(p);
    vec3 f = fract(p);
    vec3 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(mix(dot(hash3(i + vec3(0,0,0)), f - vec3(0,0,0)),
                       dot(hash3(i + vec3(1,0,0)), f - vec3(1,0,0)), u.x),
                   mix(dot(hash3(i + vec3(0,1,0)), f - vec3(0,1,0)),
                       dot(hash3(i + vec3(1,1,0)), f - vec3(1,1,0)), u.x), u.y),
               mix(mix(dot(hash3(i + vec3(0,0,1)), f - vec3(0,0,1)),
                       dot(hash3(i + vec3(1,0,1)), f - vec3(1,0,1)), u.x),
                   mix(dot(hash3(i + vec3(0,1,1)), f - vec3(0,1,1)),
                       dot(hash3(i + vec3(1,1,1)), f - vec3(1,1,1)), u.x), u.y), u.z);
  }
  float fbm(vec3 p) {
    float v = 0.0;
    float a = 0.5;
    for (int i = 0; i < 4; i++) {
      v += a * noise(p);
      p *= 2.0;
      a *= 0.5;
    }
    return v;
  }

  void main() {
    vec3 p = vWorldPos * 0.45;
    float t = uTime * 0.4;
    float n = fbm(p + vec3(t * 0.5, t * 0.3, -t * 0.4));
    n = pow(abs(n), 0.55);
    // Rim lighting using normal-vs-view angle
    vec3 V = normalize(cameraPosition - vWorldPos);
    float rim = 1.0 - max(dot(vNormal, V), 0.0);
    rim = pow(rim, 2.5);
    // Pulse the whole thing slowly
    float pulse = 0.85 + sin(uTime * 0.9) * 0.15;
    vec3 col = mix(uCoolColor, uHotColor, n * pulse) + rim * uHotColor * 0.7;
    col *= uIntensity * pulse;
    float alpha = (0.25 + n * 0.8 + rim * 0.6) * 0.85;
    gl_FragColor = vec4(col, alpha);
  }
`

function PlasmaCore({
  scale = 1, position = [0, 0, 0] as [number, number, number],
  hotColor = '#FFFFFF', coolColor = '#3AB6FF', intensity = 1,
}: {
  scale?: number; position?: [number, number, number];
  hotColor?: string; coolColor?: string; intensity?: number;
}) {
  const material = useMemo(() => new THREE.ShaderMaterial({
    vertexShader: PLASMA_VERT,
    fragmentShader: PLASMA_FRAG,
    uniforms: {
      uTime:      { value: 0 },
      uHotColor:  { value: new THREE.Color(hotColor) },
      uCoolColor: { value: new THREE.Color(coolColor) },
      uIntensity: { value: intensity },
    },
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
    side: THREE.DoubleSide,
  }), [hotColor, coolColor, intensity])

  useFrame(({ clock }) => {
    material.uniforms.uTime.value = clock.elapsedTime
    // Voice / thinking energy boosts plasma intensity
    material.uniforms.uIntensity.value = intensity + energyValue.current * 0.8
  })

  return (
    <mesh position={position} scale={scale} material={material}>
      <icosahedronGeometry args={[1, 3]} />
    </mesh>
  )
}

// ── Animated mist plane (alpha-shader fog volume) ────────────────────────────
//
// A horizontal plane with a custom shader that samples animated 3D-ish noise
// for rolling fog. Cheap, looks like volumetric mist.

const MIST_VERT = /* glsl */`
  varying vec2 vUv;
  void main() {
    vUv = uv;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`
const MIST_FRAG = /* glsl */`
  precision mediump float;
  varying vec2 vUv;
  uniform float uTime;
  uniform vec3 uColor;
  uniform float uOpacity;

  // 2D hash + value noise
  float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
  float noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    float a = hash(i);
    float b = hash(i + vec2(1.0, 0.0));
    float c = hash(i + vec2(0.0, 1.0));
    float d = hash(i + vec2(1.0, 1.0));
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
  }
  float fbm(vec2 p) {
    float v = 0.0;
    float a = 0.5;
    for (int i = 0; i < 4; i++) {
      v += a * noise(p);
      p *= 2.0;
      a *= 0.5;
    }
    return v;
  }

  void main() {
    vec2 uv = vUv;
    float t = uTime * 0.06;
    float n = fbm(uv * 3.0 + vec2(t, t * 0.5));
    n = pow(n, 1.6);
    // Edge mask so we don't see hard plane edges
    float edge = smoothstep(0.0, 0.18, uv.y) * smoothstep(1.0, 0.82, uv.y)
               * smoothstep(0.0, 0.12, uv.x) * smoothstep(1.0, 0.88, uv.x);
    gl_FragColor = vec4(uColor, n * edge * uOpacity);
  }
`

function MistPlane({
  position = [0, 0, 0] as [number, number, number],
  scale = 40,
  color = '#2A88D8',
  opacity = 0.55,
}: { position?: [number, number, number]; scale?: number; color?: string; opacity?: number }) {
  const mat = useMemo(() => new THREE.ShaderMaterial({
    vertexShader: MIST_VERT,
    fragmentShader: MIST_FRAG,
    uniforms: {
      uTime:    { value: 0 },
      uColor:   { value: new THREE.Color(color) },
      uOpacity: { value: opacity },
    },
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  }), [color, opacity])

  useFrame(({ clock }) => {
    mat.uniforms.uTime.value = clock.elapsedTime
  })

  return (
    <mesh position={position} rotation={[-Math.PI / 2, 0, 0]} material={mat}>
      <planeGeometry args={[scale, scale, 1, 1]} />
    </mesh>
  )
}

// ── Twinkling starfield ──────────────────────────────────────────────────────

function StarField({ count = 800, radius = 80, twinkle = true }: { count?: number; radius?: number; twinkle?: boolean }) {
  const ref = useRef<THREE.Points>(null)
  const matRef = useRef<THREE.ShaderMaterial>(null)

  const { positions, phases } = useMemo(() => {
    const pos = new Float32Array(count * 3)
    const ph  = new Float32Array(count)
    for (let i = 0; i < count; i++) {
      // Distribute in a thick spherical shell so depth feels real
      const r = radius * (0.6 + Math.random() * 0.4)
      const phi = Math.acos(2 * Math.random() - 1)
      const theta = Math.random() * Math.PI * 2
      pos[i*3+0] = r * Math.sin(phi) * Math.cos(theta)
      pos[i*3+1] = r * Math.cos(phi)
      pos[i*3+2] = r * Math.sin(phi) * Math.sin(theta)
      ph[i] = Math.random() * Math.PI * 2
    }
    return { positions: pos, phases: ph }
  }, [count, radius])

  const material = useMemo(() => {
    const m = new THREE.ShaderMaterial({
      uniforms: {
        uTime: { value: 0 },
        uSize: { value: 0.7 },
      },
      vertexShader: /* glsl */`
        attribute float phase;
        uniform float uTime;
        uniform float uSize;
        varying float vTwinkle;
        void main() {
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          gl_Position = projectionMatrix * mv;
          float t = sin(uTime * 1.2 + phase) * 0.5 + 0.5;
          vTwinkle = pow(t, 3.0);
          // Tight clamp so distant stars stay pin-points, never bloated discs
          float sz = uSize * (0.5 + vTwinkle * 0.7) * (90.0 / max(-mv.z, 0.1));
          gl_PointSize = clamp(sz, 0.5, 3.5);
        }
      `,
      fragmentShader: /* glsl */`
        precision mediump float;
        varying float vTwinkle;
        void main() {
          vec2 c = gl_PointCoord - 0.5;
          float d = length(c);
          float a = smoothstep(0.5, 0.0, d) * (0.35 + vTwinkle * 0.6);
          gl_FragColor = vec4(vec3(0.85, 0.92, 1.0) * (0.5 + vTwinkle), a);
        }
      `,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    })
    return m
  }, [])

  useFrame(({ clock }) => {
    if (matRef.current && twinkle) matRef.current.uniforms.uTime.value = clock.elapsedTime
  })

  return (
    <points ref={ref}>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[positions, 3]} />
        <bufferAttribute attach="attributes-phase" args={[phases, 1]} />
      </bufferGeometry>
      <primitive object={material} ref={matRef} attach="material" />
    </points>
  )
}

// ── IDLE SCENE ───────────────────────────────────────────────────────────────

function IdleScene({ budget }: { budget: QualityBudget }) {
  return (
    <>
      <ambientLight intensity={0.05} />
      <pointLight position={[0, 0, 0]} intensity={2} color="#5CC0FF" distance={30} />

      {/* Distant starfield */}
      <StarField count={budget.stars} radius={70} />

      {/* Slow ambient motes drifting upward through the scene */}
      <AmbientMotes count={budget.motes} bounds={{ x: 22, y: 18, z: 16 }} />

      {/* Volumetric mist drifting across the floor */}
      <MistPlane position={[0, -2.6, 0]} scale={45} color="#2A6FA8" opacity={0.45} />
      <MistPlane position={[0, -2.4, 0]} scale={35} color="#5CC0FF" opacity={0.25} />

      {/* The lonely living core just above the misty plane — reacts to voice */}
      <SoftGlow size={5} color="#3AB6FF" opacity={0.5} position={[0, -1.7, 0]} />
      <AudioReactiveCore position={[0, -1.7, 0]} scale={0.62} colorA="#163E72" colorB="#BFE6FF" />

      {/* Water-like reflection band with animated ripple shader */}
      <WaterPlane position={[0, -2.55, 0]} size={24} />
    </>
  )
}

// Procedural water surface — animated noise ripples + faint vertical glow band
// for reflection from the orb above.
const WATER_VERT = /* glsl */`
  varying vec2 vUv;
  varying vec3 vPos;
  void main() {
    vUv = uv;
    vPos = position;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`
const WATER_FRAG = /* glsl */`
  precision mediump float;
  varying vec2 vUv;
  uniform float uTime;
  uniform vec3 uColor;
  uniform vec3 uReflectColor;

  float hash(vec2 p) { return fract(sin(dot(p, vec2(127.1, 311.7))) * 43758.5453); }
  float noise(vec2 p) {
    vec2 i = floor(p);
    vec2 f = fract(p);
    float a = hash(i);
    float b = hash(i + vec2(1.0, 0.0));
    float c = hash(i + vec2(0.0, 1.0));
    float d = hash(i + vec2(1.0, 1.0));
    vec2 u = f * f * (3.0 - 2.0 * f);
    return mix(mix(a, b, u.x), mix(c, d, u.x), u.y);
  }

  void main() {
    vec2 uv = vUv * 2.0 - 1.0;
    float dist = length(uv);
    float t = uTime * 0.5;

    // Radial edge fade — the plane completely dissolves toward its edges so
    // there is NO visible rectangle / trapezoid. Everything past 0.65 fades.
    float edgeFade = smoothstep(1.0, 0.45, dist);

    // Concentric ripples emanating from the orb (center)
    float ripple = sin(dist * 16.0 - t * 4.0) * 0.5 + 0.5;
    ripple *= smoothstep(0.9, 0.0, dist);

    // Animated surface shimmer
    float surf = noise(uv * 9.0 + vec2(t, t * 0.3))
               * noise(uv * 20.0 - vec2(-t, t * 0.5));
    surf = pow(surf, 1.6);

    // Soft vertical reflection column directly beneath the orb
    float reflectBand = smoothstep(0.12, 0.0, abs(uv.x))
                      * smoothstep(1.0, 0.0, max(0.0, uv.y))
                      * (0.6 + ripple * 0.35 + surf * 0.4);

    vec3 col = uColor * 0.5 + uReflectColor * reflectBand;
    float alpha = (0.1 + reflectBand * 0.55 + surf * 0.08) * edgeFade;
    gl_FragColor = vec4(col, alpha);
  }
`

function WaterPlane({ position, size }: { position: [number, number, number]; size: number }) {
  const material = useMemo(() => new THREE.ShaderMaterial({
    vertexShader: WATER_VERT,
    fragmentShader: WATER_FRAG,
    uniforms: {
      uTime:         { value: 0 },
      uColor:        { value: new THREE.Color('#08203E') },
      uReflectColor: { value: new THREE.Color('#5CC0FF') },
    },
    transparent: true,
    depthWrite: false,
  }), [])
  useFrame(({ clock }) => { material.uniforms.uTime.value = clock.elapsedTime })
  return (
    <mesh position={position} rotation={[-Math.PI / 2, 0, 0]} material={material}>
      <planeGeometry args={[size, size * 0.6, 1, 1]} />
    </mesh>
  )
}

// Slow ambient motes — wide volumetric drift through the scene, very subtle
function AmbientMotes({ count = 120, bounds = { x: 20, y: 16, z: 14 } }: { count?: number; bounds?: { x: number; y: number; z: number } }) {
  const ref = useRef<THREE.Points>(null)
  const { positions, speeds } = useMemo(() => {
    const pos = new Float32Array(count * 3)
    const sp = new Float32Array(count)
    for (let i = 0; i < count; i++) {
      pos[i*3+0] = (Math.random() - 0.5) * bounds.x
      pos[i*3+1] = (Math.random() - 0.5) * bounds.y
      pos[i*3+2] = (Math.random() - 0.5) * bounds.z
      sp[i] = 0.05 + Math.random() * 0.18
    }
    return { positions: pos, speeds: sp }
  }, [count, bounds.x, bounds.y, bounds.z])

  useFrame((_, delta) => {
    if (!ref.current) return
    const arr = ref.current.geometry.attributes.position.array as Float32Array
    for (let i = 0; i < count; i++) {
      arr[i*3+1] += speeds[i] * delta
      if (arr[i*3+1] > bounds.y / 2) {
        arr[i*3+1] = -bounds.y / 2
        arr[i*3+0] = (Math.random() - 0.5) * bounds.x
        arr[i*3+2] = (Math.random() - 0.5) * bounds.z
      }
    }
    ref.current.geometry.attributes.position.needsUpdate = true
  })

  return (
    <points ref={ref}>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[positions, 3]} />
      </bufferGeometry>
      <pointsMaterial color="#9FE0FF" size={0.04} transparent opacity={0.35} sizeAttenuation blending={THREE.AdditiveBlending} depthWrite={false} />
    </points>
  )
}

// ── BLOOM SCENE ──────────────────────────────────────────────────────────────
//
// Dense orbital sphere with 24+ ellipses at varied tilts and rotation speeds.
// Each carries a traveling light packet. Plus a rising particle column and
// a warm orange memory marker on its own orbit.

function OrbitRing({
  rx, ry, rz, tilt, speed, lightOffset, color = '#5CC0FF',
}: {
  rx: number; ry: number; rz: number; tilt: [number, number, number];
  speed: number; lightOffset: number; color?: string;
}) {
  // Two nested groups: outer holds the fixed tilt, inner does the live Y rotation.
  // This way the tilt's Y axis component isn't overwritten by useFrame.
  const spinRef = useRef<THREE.Group>(null)
  const lightRef = useRef<THREE.Mesh>(null)
  const lightHaloRef = useRef<THREE.Sprite>(null)

  const curve = useMemo(() => {
    const pts: THREE.Vector3[] = []
    const segs = 128
    for (let i = 0; i <= segs; i++) {
      const a = (i / segs) * Math.PI * 2
      pts.push(new THREE.Vector3(Math.cos(a) * rx, Math.sin(a) * ry, Math.sin(a * 1.0) * rz))
    }
    return new THREE.CatmullRomCurve3(pts, true)
  }, [rx, ry, rz])

  useFrame(({ clock }) => {
    if (spinRef.current) {
      spinRef.current.rotation.y = clock.elapsedTime * speed * 0.5
    }
    if (lightRef.current) {
      const t = ((clock.elapsedTime * speed * 0.7) + lightOffset) % 1
      const p = curve.getPointAt(t)
      lightRef.current.position.copy(p)
      if (lightHaloRef.current) lightHaloRef.current.position.copy(p)
    }
  })

  // Thin crisp line geometry following the curve (NOT a fat tube)
  const lineGeom = useMemo(() => {
    const pts = curve.getPoints(160)
    return new THREE.BufferGeometry().setFromPoints(pts)
  }, [curve])

  // Dense bright point-nodes scattered along the curve — the "stars on the
  // lines" that give the reference its delicate filigree look.
  const nodeGeom = useMemo(() => {
    const count = 26
    const arr = new Float32Array(count * 3)
    for (let i = 0; i < count; i++) {
      const p = curve.getPointAt((i / count + Math.random() * 0.02) % 1)
      arr[i*3+0] = p.x; arr[i*3+1] = p.y; arr[i*3+2] = p.z
    }
    return new THREE.BufferGeometry().setAttribute(
      'position', new THREE.BufferAttribute(arr, 3))
  }, [curve])

  return (
    <group rotation={tilt}>
      <group ref={spinRef}>
        {/* Hairline orbital curve */}
        <line>
          <primitive object={lineGeom} attach="geometry" />
          <lineBasicMaterial color={color} transparent opacity={0.28} depthWrite={false} />
        </line>
        {/* Bright point-nodes along the curve */}
        <points geometry={nodeGeom}>
          <pointsMaterial
            color="#CFE9FF"
            size={0.11}
            sizeAttenuation
            transparent
            opacity={0.95}
            depthWrite={false}
            blending={THREE.AdditiveBlending}
          />
        </points>
        {/* Single small traveling light packet */}
        <mesh ref={lightRef}>
          <sphereGeometry args={[0.05, 8, 8]} />
          <meshBasicMaterial color="#FFFFFF" />
        </mesh>
        <sprite ref={lightHaloRef} scale={[0.4, 0.4, 1]}>
          <spriteMaterial
            map={GLOW_TEXTURE || undefined}
            color={color}
            transparent
            opacity={0.7}
            depthWrite={false}
            blending={THREE.AdditiveBlending}
          />
        </sprite>
      </group>
    </group>
  )
}

function ParticleColumn({ count = 220, height = 12 }: { count?: number; height?: number }) {
  const ref = useRef<THREE.Points>(null)

  const { positions, speeds, sizes } = useMemo(() => {
    const pos = new Float32Array(count * 3)
    const sp  = new Float32Array(count)
    const sz  = new Float32Array(count)
    for (let i = 0; i < count; i++) {
      pos[i*3+0] = (Math.random() - 0.5) * 0.6
      pos[i*3+1] = Math.random() * height - height * 0.2
      pos[i*3+2] = (Math.random() - 0.5) * 0.6
      sp[i] = 0.4 + Math.random() * 1.4
      sz[i] = 0.5 + Math.random() * 1.4
    }
    return { positions: pos, speeds: sp, sizes: sz }
  }, [count, height])

  useFrame((_, delta) => {
    if (!ref.current) return
    const arr = ref.current.geometry.attributes.position.array as Float32Array
    for (let i = 0; i < count; i++) {
      arr[i*3+1] += speeds[i] * delta * 0.8
      if (arr[i*3+1] > height) {
        arr[i*3+1] = -height * 0.2
        arr[i*3+0] = (Math.random() - 0.5) * 0.6
        arr[i*3+2] = (Math.random() - 0.5) * 0.6
      }
    }
    ref.current.geometry.attributes.position.needsUpdate = true
  })

  const material = useMemo(() =>
    new THREE.ShaderMaterial({
      uniforms: { uHeight: { value: height } },
      vertexShader: /* glsl */`
        attribute float size;
        uniform float uHeight;
        varying float vY;
        void main() {
          vec4 mv = modelViewMatrix * vec4(position, 1.0);
          vY = position.y / uHeight;
          gl_Position = projectionMatrix * mv;
          gl_PointSize = size * (140.0 / max(-mv.z, 0.1));
        }
      `,
      fragmentShader: /* glsl */`
        precision mediump float;
        varying float vY;
        void main() {
          vec2 c = gl_PointCoord - 0.5;
          float d = length(c);
          float a = smoothstep(0.5, 0.0, d) * 0.75;
          // Brighter near the orb (low Y), fading upward
          a *= (1.0 - clamp(vY, 0.0, 1.0)) * 0.9 + 0.1;
          gl_FragColor = vec4(0.7, 0.88, 1.0, a);
        }
      `,
      transparent: true,
      depthWrite: false,
      blending: THREE.AdditiveBlending,
    })
  , [height])

  return (
    <points ref={ref}>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[positions, 3]} />
        <bufferAttribute attach="attributes-size" args={[sizes, 1]} />
      </bufferGeometry>
      <primitive object={material} attach="material" />
    </points>
  )
}

function BloomScene({ budget }: { budget: QualityBudget }) {
  // 38 ellipses at varied parameters — dense orbital cage, every line moving
  const rings = useMemo(() => {
    const golden = 2.39996
    return Array.from({ length: 38 }, (_, i) => {
      const angle = i * golden
      const rx = 3.2 + (i % 8) * 0.5
      const ry = rx * (0.24 + ((i * 13) % 7) * 0.05)
      const rz = (i % 5) * 0.18
      const tilt: [number, number, number] = [
        Math.sin(angle) * 0.95,
        angle * 0.3,
        Math.cos(angle) * 0.55,
      ]
      return {
        id: i,
        rx, ry, rz, tilt,
        speed: 0.04 + (i % 11) * 0.022,
        lightOffset: ((i * 0.157) % 1),
      }
    })
  }, [])

  return (
    <>
      <ambientLight intensity={0.05} />
      <pointLight position={[0, 0, 0]} intensity={3} color="#5CC0FF" distance={40} />

      <StarField count={budget.stars} radius={70} />

      {/* Floor mist for grounding */}
      <MistPlane position={[0, -3.5, 0]} scale={40} color="#1A5E9C" opacity={0.4} />

      {/* The central orb sits at the bottom of the orbital cluster.
          Layered halo sprites + a procedural plasma core for living surface. */}
      <group position={[0, -2.8, 0]}>
        <SoftGlow size={8}  color="#1A5E9C" opacity={0.4} />
        <SoftGlow size={4}  color="#3AB6FF" opacity={0.6} />
        <AudioReactiveCore scale={0.85} colorA="#163E72" colorB="#CFE9FF" />
        {/* Voice-reactive ripple ring expanding outward from the orb */}
        <BrainWave phaseOffset={0} speed={0.5} color="#9AD8FF" />
      </group>

      {/* Rising particle column above the orb */}
      <group position={[0, -2, 0]}>
        <ParticleColumn count={budget.column} height={12} />
      </group>

      {/* Orbital cage centered above the orb */}
      <group position={[0, 0, 0]}>
        {rings.map(r => (
          <OrbitRing key={r.id} {...r} />
        ))}
        {/* Warm orange memory anchor on its own slower orbit */}
        <OrbitRing
          rx={5.8} ry={1.7} rz={0.4}
          tilt={[0.35, 0.7, -0.2]}
          speed={0.03}
          lightOffset={0}
          color="#FFB070"
        />
      </group>
    </>
  )
}

// ── BRAIN SCENE ──────────────────────────────────────────────────────────────
//
// 200+ curved Bezier filaments radiating from a central plasma core. ~25
// bright satellite nodes pulse independently. Signal pulses travel along
// selected filaments via shader-driven dashOffset.

function SignalPackets({ paths, count = 14 }: { paths: { start: THREE.Vector3; end: THREE.Vector3; cp1: THREE.Vector3; cp2: THREE.Vector3 }[]; count?: number }) {
  const meshRef = useRef<THREE.InstancedMesh>(null)
  const tmpObj = useMemo(() => new THREE.Object3D(), [])

  // Assign each instance to a path with a random phase
  const slots = useMemo(() => Array.from({ length: count }, (_, i) => ({
    pathIndex: i % paths.length,
    phase: (i / count + Math.random() * 0.4) % 1,
    speed: 0.12 + Math.random() * 0.22,
    warm: Math.random() < 0.15,
  })), [count, paths.length])

  useFrame((_, delta) => {
    if (!meshRef.current) return
    slots.forEach((slot, i) => {
      slot.phase = (slot.phase + delta * slot.speed) % 1
      const path = paths[slot.pathIndex]
      const t = slot.phase
      const u = 1 - t
      // Cubic Bezier point
      const x = u*u*u * path.start.x + 3*u*u*t * path.cp1.x + 3*u*t*t * path.cp2.x + t*t*t * path.end.x
      const y = u*u*u * path.start.y + 3*u*u*t * path.cp1.y + 3*u*t*t * path.cp2.y + t*t*t * path.end.y
      const z = u*u*u * path.start.z + 3*u*u*t * path.cp1.z + 3*u*t*t * path.cp2.z + t*t*t * path.end.z
      tmpObj.position.set(x, y, z)
      const s = 0.06 + Math.sin(t * Math.PI) * 0.08
      tmpObj.scale.setScalar(s)
      tmpObj.updateMatrix()
      meshRef.current!.setMatrixAt(i, tmpObj.matrix)
      // Color
      const c = slot.warm
        ? new THREE.Color(1, 0.7, 0.4)
        : new THREE.Color(0.7, 0.9, 1)
      meshRef.current!.setColorAt(i, c)
    })
    meshRef.current.instanceMatrix.needsUpdate = true
    if (meshRef.current.instanceColor) meshRef.current.instanceColor.needsUpdate = true
  })

  return (
    <instancedMesh ref={meshRef} args={[undefined, undefined, count]}>
      <sphereGeometry args={[1, 8, 8]} />
      <meshBasicMaterial vertexColors />
    </instancedMesh>
  )
}

// Shader for living neural filaments — vertex wave displacement + traveling
// light pulses + brightness breathing. Makes the network feel alive.
const FILAMENT_VERT = /* glsl */`
  attribute float aDist;
  attribute float aFiber;
  varying vec3 vColor;
  varying float vDist;
  varying float vFiber;
  uniform float uTime;
  uniform float uBreath;
  void main() {
    vColor = color;
    vDist = aDist;
    vFiber = aFiber;
    // Subtle wave displacement perpendicular to the filament path
    float wave = sin(uTime * 0.7 + aFiber * 2.3 + aDist * 6.0) * 0.04
               + cos(uTime * 1.1 + aFiber * 3.7 - aDist * 4.0) * 0.025;
    vec3 displaced = position + normalize(position + vec3(0.01)) * wave;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(displaced, 1.0);
  }
`
const FILAMENT_FRAG = /* glsl */`
  precision mediump float;
  varying vec3 vColor;
  varying float vDist;
  varying float vFiber;
  uniform float uTime;
  uniform float uBreath;
  void main() {
    // Traveling light pulse — bright band sweeps along each filament
    float phase = mod(uTime * 0.45 + vFiber * 0.31, 1.0);
    float pulse = exp(-pow((vDist - phase) * 12.0, 2.0));
    // Secondary slower pulse for layered firing
    float phase2 = mod(uTime * 0.22 + vFiber * 0.71, 1.0);
    float pulse2 = exp(-pow((vDist - phase2) * 9.0, 2.0)) * 0.6;
    // Overall breathing of the entire network
    float breath = 0.7 + sin(uTime * 0.5) * 0.15 + uBreath * 0.3;
    float brightness = breath + pulse * 2.0 + pulse2 * 1.2;
    vec3 col = vColor * brightness;
    float alpha = 0.55 + pulse * 0.6 + pulse2 * 0.3;
    gl_FragColor = vec4(col, alpha);
  }
`

// Updated filament builder — now also outputs per-vertex distance along the
// filament (0 at core, 1 at tip) and a per-filament index for shader use.
function buildLivingFilaments(count: number, seed: number = 42): {
  geom: THREE.BufferGeometry; endpoints: THREE.Vector3[];
} {
  const SEGMENTS = 22
  const segPerLine = SEGMENTS - 1
  const positions = new Float32Array(count * segPerLine * 2 * 3)
  const colors    = new Float32Array(count * segPerLine * 2 * 3)
  const dists     = new Float32Array(count * segPerLine * 2)
  const fibers    = new Float32Array(count * segPerLine * 2)
  let ptr = 0, cptr = 0, dptr = 0, fptr = 0
  const endpoints: THREE.Vector3[] = []

  let s = seed
  const rand = () => { s = (s * 9301 + 49297) % 233280; return s / 233280 }

  for (let i = 0; i < count; i++) {
    const phi = Math.acos(2 * rand() - 1)
    const theta = rand() * Math.PI * 2
    const length = 5.5 + rand() * 6.5
    const end = new THREE.Vector3(
      Math.sin(phi) * Math.cos(theta) * length,
      Math.cos(phi) * length,
      Math.sin(phi) * Math.sin(theta) * length,
    )
    const start = end.clone().normalize().multiplyScalar(0.4 + rand() * 0.5)
    const dir = end.clone().sub(start)
    const perpA = new THREE.Vector3(-dir.z, dir.x, dir.y).normalize()
    const perpB = new THREE.Vector3().crossVectors(dir, perpA).normalize()
    const swing = 1.4 + rand() * 3
    const cp1 = start.clone().lerp(end, 0.33)
      .addScaledVector(perpA, (rand() - 0.5) * swing)
      .addScaledVector(perpB, (rand() - 0.5) * swing)
    const cp2 = start.clone().lerp(end, 0.66)
      .addScaledVector(perpA, (rand() - 0.5) * swing)
      .addScaledVector(perpB, (rand() - 0.5) * swing)
    const curve = new THREE.CubicBezierCurve3(start, cp1, cp2, end)
    const pts = curve.getPoints(segPerLine)

    const fiberId = i / count

    for (let j = 0; j < pts.length - 1; j++) {
      const t0 = j / segPerLine
      const t1 = (j + 1) / segPerLine
      const b0 = Math.pow(1 - t0, 1.5)
      const b1 = Math.pow(1 - t1, 1.5)
      positions[ptr++] = pts[j].x;    positions[ptr++] = pts[j].y;    positions[ptr++] = pts[j].z
      positions[ptr++] = pts[j+1].x;  positions[ptr++] = pts[j+1].y;  positions[ptr++] = pts[j+1].z
      colors[cptr++] = 0.45 + b0 * 0.45
      colors[cptr++] = 0.7  + b0 * 0.25
      colors[cptr++] = 1.0
      colors[cptr++] = 0.45 + b1 * 0.45
      colors[cptr++] = 0.7  + b1 * 0.25
      colors[cptr++] = 1.0
      dists[dptr++] = t0
      dists[dptr++] = t1
      fibers[fptr++] = fiberId
      fibers[fptr++] = fiberId
    }
    endpoints.push(end)
  }

  const geom = new THREE.BufferGeometry()
  geom.setAttribute('position', new THREE.BufferAttribute(positions, 3))
  geom.setAttribute('color',    new THREE.BufferAttribute(colors, 3))
  geom.setAttribute('aDist',    new THREE.BufferAttribute(dists, 1))
  geom.setAttribute('aFiber',   new THREE.BufferAttribute(fibers, 1))
  return { geom, endpoints }
}

function LivingFilaments({ geom }: { geom: THREE.BufferGeometry }) {
  const matRef = useRef<THREE.ShaderMaterial>(null)
  const material = useMemo(() => new THREE.ShaderMaterial({
    vertexShader: FILAMENT_VERT,
    fragmentShader: FILAMENT_FRAG,
    uniforms: {
      uTime: { value: 0 },
      uBreath: { value: 0 },
    },
    vertexColors: true,
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  }), [])

  useFrame(({ clock }) => {
    material.uniforms.uTime.value = clock.elapsedTime
  })

  return (
    <lineSegments geometry={geom}>
      <primitive object={material} attach="material" ref={matRef} />
    </lineSegments>
  )
}

function BrainScene({ realNodes, budget }: { realNodes: RealNode[]; budget: QualityBudget }) {
  // Build the living filament network with per-vertex distance + fiber id.
  const { geom, endpoints } = useMemo(() => buildLivingFilaments(budget.filaments, 42), [budget.filaments])

  // Pick 14 signal paths — re-derive Bezier control points for each
  const signalPaths = useMemo(() => {
    const out: { start: THREE.Vector3; end: THREE.Vector3; cp1: THREE.Vector3; cp2: THREE.Vector3 }[] = []
    let s = 123
    const rand = () => { s = (s * 9301 + 49297) % 233280; return s / 233280 }
    const stride = Math.max(1, Math.floor(endpoints.length / 14))
    for (let i = 0; i < endpoints.length && out.length < 14; i += stride) {
      const end = endpoints[i]
      const start = end.clone().normalize().multiplyScalar(0.4)
      const dir = end.clone().sub(start)
      const perpA = new THREE.Vector3(-dir.z, dir.x, dir.y).normalize()
      const perpB = new THREE.Vector3().crossVectors(dir, perpA).normalize()
      const swing = 1.4 + rand() * 3
      const cp1 = start.clone().lerp(end, 0.33)
        .addScaledVector(perpA, (rand() - 0.5) * swing)
        .addScaledVector(perpB, (rand() - 0.5) * swing)
      const cp2 = start.clone().lerp(end, 0.66)
        .addScaledVector(perpA, (rand() - 0.5) * swing)
        .addScaledVector(perpB, (rand() - 0.5) * swing)
      out.push({ start, end, cp1, cp2 })
    }
    return out
  }, [endpoints])

  // Satellite anchor positions — pick endpoint nodes that are well-spread
  const satellites = useMemo(() => {
    const picked: THREE.Vector3[] = []
    const used = new Set<number>()
    for (let attempt = 0; attempt < 40 && picked.length < 14; attempt++) {
      const i = (attempt * 17) % endpoints.length
      if (used.has(i)) continue
      // Reject if too close to an already-picked one
      const p = endpoints[i]
      let ok = true
      for (const q of picked) {
        if (p.distanceTo(q) < 4) { ok = false; break }
      }
      if (ok) { picked.push(p); used.add(i) }
    }
    return picked
  }, [endpoints])

  const groupRef = useRef<THREE.Group>(null)
  useFrame(({ clock }) => {
    if (groupRef.current) {
      groupRef.current.rotation.y = clock.elapsedTime * 0.04
      groupRef.current.rotation.x = Math.sin(clock.elapsedTime * 0.05) * 0.1
    }
  })

  return (
    <>
      <ambientLight intensity={0.05} />
      <pointLight position={[0, 0, 0]} intensity={3} color="#5CC0FF" distance={40} />

      <StarField count={budget.stars} radius={90} />

      <group ref={groupRef}>
        {/* Outer atmospheric halo + audio-reactive living core */}
        <SoftGlow size={13} color="#1A5E9C" opacity={0.32} />
        <SoftGlow size={7}  color="#3AB6FF" opacity={0.5} />
        <AudioReactiveCore scale={1.5} colorA="#163E72" colorB="#CFE9FF" detail={5} />

        {/* Curved organic filaments — living shader with traveling pulses */}
        <LivingFilaments geom={geom} />

        {/* Satellite anchor stars */}
        {satellites.map((p, i) => (
          <SatelliteNode key={i} position={[p.x, p.y, p.z]} delay={(i * 0.45) % 4} warm={i === 3 || i === 9} />
        ))}

        {/* Signal pulses traveling inward along selected paths */}
        <SignalPackets paths={signalPaths} count={budget.signals} />

        {/* Memory dust scattered through the brain volume */}
        <BrainDust count={budget.dust} />

        {/* Three offset brain wave pulses — gives a layered breathing field */}
        <BrainWave phaseOffset={0}    speed={0.35} color="#9AD8FF" />
        <BrainWave phaseOffset={0.33} speed={0.28} color="#5CC0FF" />
        <BrainWave phaseOffset={0.66} speed={0.42} color="#CFE9FF" />
      </group>
    </>
  )
}

function SatelliteNode({ position, delay, warm }: { position: [number, number, number]; delay: number; warm?: boolean }) {
  const haloRef = useRef<THREE.Sprite>(null)
  const coreRef = useRef<THREE.Mesh>(null)
  const phase0 = useMemo(() => delay, [delay])

  useFrame(({ clock }) => {
    const t = clock.elapsedTime + phase0
    const pulse = (Math.sin(t * 1.6) * 0.5 + 0.5)
    if (haloRef.current) {
      const s = 0.9 + pulse * 0.8
      haloRef.current.scale.set(s, s, 1)
      ;(haloRef.current.material as THREE.SpriteMaterial).opacity = 0.4 + pulse * 0.55
    }
    if (coreRef.current) {
      coreRef.current.scale.setScalar(0.7 + pulse * 0.5)
    }
  })

  const hue = warm ? '#FFB070' : '#9FE0FF'

  return (
    <group position={position}>
      <sprite ref={haloRef} scale={[1.2, 1.2, 1]}>
        <spriteMaterial
          map={GLOW_TEXTURE || undefined}
          color={hue}
          transparent
          opacity={0.7}
          depthWrite={false}
          blending={THREE.AdditiveBlending}
        />
      </sprite>
      <mesh ref={coreRef}>
        <sphereGeometry args={[0.12, 12, 12]} />
        <meshBasicMaterial color="#FFFFFF" />
      </mesh>
    </group>
  )
}

function BrainDust({ count = 900 }: { count?: number }) {
  const positions = useMemo(() => {
    const arr = new Float32Array(count * 3)
    for (let i = 0; i < count; i++) {
      const r = 1.8 + Math.random() * 9
      const phi = Math.acos(2 * Math.random() - 1)
      const theta = Math.random() * Math.PI * 2
      arr[i*3+0] = r * Math.sin(phi) * Math.cos(theta)
      arr[i*3+1] = r * Math.cos(phi)
      arr[i*3+2] = r * Math.sin(phi) * Math.sin(theta)
    }
    return arr
  }, [count])

  return (
    <points>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[positions, 3]} />
      </bufferGeometry>
      <pointsMaterial color="#9AD8FF" size={0.05} transparent opacity={0.5} sizeAttenuation />
    </points>
  )
}

// ── Transition burst — particle explosion outward at state change ────────────

function TransitionBurst({ triggerKey }: { triggerKey: string }) {
  const ref = useRef<THREE.Points>(null)
  const N = 120

  const { positions, velocities } = useMemo(() => {
    const pos = new Float32Array(N * 3)
    const vel = new Float32Array(N * 3)
    for (let i = 0; i < N; i++) {
      pos[i*3+0] = 0; pos[i*3+1] = 0; pos[i*3+2] = 0
      const phi = Math.acos(2 * Math.random() - 1)
      const theta = Math.random() * Math.PI * 2
      const speed = 4 + Math.random() * 8
      vel[i*3+0] = Math.sin(phi) * Math.cos(theta) * speed
      vel[i*3+1] = Math.cos(phi) * speed
      vel[i*3+2] = Math.sin(phi) * Math.sin(theta) * speed
    }
    return { positions: pos, velocities: vel }
  }, [])

  const startT = useRef(0)
  const active = useRef(false)

  useEffect(() => {
    active.current = true
    startT.current = performance.now() / 1000
    if (!ref.current) return
    const arr = ref.current.geometry.attributes.position.array as Float32Array
    for (let i = 0; i < arr.length; i++) arr[i] = 0
    ref.current.geometry.attributes.position.needsUpdate = true
  }, [triggerKey])

  useFrame((_, delta) => {
    if (!ref.current || !active.current) return
    const elapsed = (performance.now() / 1000) - startT.current
    if (elapsed > 2.5) { active.current = false; return }
    const arr = ref.current.geometry.attributes.position.array as Float32Array
    const drag = Math.max(0.85, 1 - delta * 0.8)
    for (let i = 0; i < N; i++) {
      arr[i*3+0] += velocities[i*3+0] * delta
      arr[i*3+1] += velocities[i*3+1] * delta
      arr[i*3+2] += velocities[i*3+2] * delta
      velocities[i*3+0] *= drag
      velocities[i*3+1] *= drag
      velocities[i*3+2] *= drag
    }
    ref.current.geometry.attributes.position.needsUpdate = true
    const mat = ref.current.material as THREE.PointsMaterial
    mat.opacity = Math.max(0, 1 - elapsed / 2.5)
  })

  return (
    <points ref={ref}>
      <bufferGeometry>
        <bufferAttribute attach="attributes-position" args={[positions, 3]} />
      </bufferGeometry>
      <pointsMaterial color="#9AD8FF" size={0.15} transparent opacity={1} sizeAttenuation blending={THREE.AdditiveBlending} depthWrite={false} />
    </points>
  )
}

// ── Brain wave — periodic outward ring pulse ─────────────────────────────────

function BrainWave({ phaseOffset = 0, speed = 0.35, color = '#9AD8FF' }: { phaseOffset?: number; speed?: number; color?: string }) {
  const ref = useRef<THREE.Mesh>(null)
  const matRef = useRef<THREE.MeshBasicMaterial>(null)
  const phase = useRef(phaseOffset)

  useFrame((_, delta) => {
    phase.current += delta * speed
    const t = phase.current % 1
    if (ref.current) {
      const s = 1 + t * 14
      ref.current.scale.set(s, s, s)
    }
    if (matRef.current) {
      // Stronger when voice energy active
      matRef.current.opacity = (1 - t) * (0.35 + energyValue.current * 0.4)
    }
  })

  return (
    <mesh ref={ref} rotation={[Math.PI / 2, 0, 0]}>
      <ringGeometry args={[0.9, 1.0, 96]} />
      <meshBasicMaterial
        ref={matRef}
        color={color}
        transparent
        opacity={0.35}
        side={THREE.DoubleSide}
        blending={THREE.AdditiveBlending}
        depthWrite={false}
      />
    </mesh>
  )
}

// ── Camera controller — smooth transitions between mode positions ────────────

const CAMERA_TARGETS: Record<CorvusState, { pos: [number, number, number]; look: [number, number, number] }> = {
  idle:  { pos: [0,  0,    14], look: [0, -1.5, 0] },
  bloom: { pos: [0,  0.6,  17], look: [0,  0,   0] },
  brain: { pos: [0,  1.0,  18], look: [0,  0,   0] },
}

function CameraRig({ state }: { state: CorvusState }) {
  const { camera } = useThree()
  const target = useRef(CAMERA_TARGETS[state])
  const currentPos = useRef(new THREE.Vector3(...CAMERA_TARGETS[state].pos))
  const currentLook = useRef(new THREE.Vector3(...CAMERA_TARGETS[state].look))

  useEffect(() => {
    target.current = CAMERA_TARGETS[state]
  }, [state])

  useFrame(({ clock }, delta) => {
    const t = target.current
    // Subtle organic sway — like the operator's hand is gently steady
    const sway = new THREE.Vector3(
      Math.sin(clock.elapsedTime * 0.13) * 0.15,
      Math.cos(clock.elapsedTime * 0.11) * 0.08,
      Math.sin(clock.elapsedTime * 0.09) * 0.12,
    )
    const desiredPos  = new THREE.Vector3(...t.pos).add(sway)
    const desiredLook = new THREE.Vector3(...t.look)
    const lerp = 1 - Math.exp(-delta * 1.5)  // exponential easing toward target
    currentPos.current.lerp(desiredPos, lerp)
    currentLook.current.lerp(desiredLook, lerp)
    camera.position.copy(currentPos.current)
    camera.lookAt(currentLook.current)
  })

  return null
}

// ── Voice/event energy hook — pulses on transcript + voice events ────────────
//
// Subscribes to the global `corvus_ws` custom event bus. When CORVUS hears the
// user (transcript), the energy spikes to 1.0 and decays exponentially. Scenes
// read this value via `useEnergy()` to make the orb / core pulse audibly.

const energyValue = { current: 0 }
if (typeof window !== 'undefined') {
  window.addEventListener('corvus_ws', (e: Event) => {
    const msg = (e as CustomEvent).detail
    if (!msg) return
    if (msg.type === 'transcript')        energyValue.current = 1.0
    if (msg.type === 'voice_listening')   energyValue.current = Math.max(energyValue.current, 0.6)
    if (msg.type === 'brain_thinking' && msg.data?.active) energyValue.current = Math.max(energyValue.current, 0.5)
  })
}

function EnergyDecay() {
  // Mounted once at the canvas root — drives the global energy decay every frame.
  useFrame((_, delta) => {
    energyValue.current = Math.max(0, energyValue.current - delta * 0.4)
  })
  return null
}

// ── Quality tier ─────────────────────────────────────────────────────────────

function useQualityTier(): 'low' | 'med' | 'high' {
  const [tier, setTier] = useState<'low' | 'med' | 'high'>('med')
  useEffect(() => {
    const cores = navigator.hardwareConcurrency || 4
    const dpr = window.devicePixelRatio || 1
    if (cores >= 8 && dpr <= 2) setTier('high')
    else if (cores >= 4) setTier('med')
    else setTier('low')
  }, [])
  return tier
}

// ── Main component ───────────────────────────────────────────────────────────

interface Props {
  state: CorvusState
  realNodes?: RealNode[]
}

// Quality budgets per tier — applied to particle / filament / star counts
// so the experience scales gracefully on weaker hardware.
interface QualityBudget {
  filaments: number
  dust:      number
  stars:     number
  column:    number
  motes:     number
  signals:   number
}
const QUALITY_BUDGET: Record<'high' | 'med' | 'low', QualityBudget> = {
  high: { filaments: 260, dust: 900, stars: 700, column: 240, motes: 120, signals: 14 },
  med:  { filaments: 180, dust: 600, stars: 500, column: 180, motes:  80, signals: 12 },
  low:  { filaments: 120, dust: 350, stars: 300, column: 120, motes:  50, signals:  8 },
}

export default function RealtimeCorvus({ state, realNodes = [] }: Props) {
  const tier = useQualityTier()
  const budget = QUALITY_BUDGET[tier]
  const [visible, setVisible] = useState(true)
  useEffect(() => {
    const onVis = () => setVisible(!document.hidden)
    document.addEventListener('visibilitychange', onVis)
    onVis()
    return () => document.removeEventListener('visibilitychange', onVis)
  }, [])

  return (
    <Canvas
      gl={{ antialias: true, alpha: false, powerPreference: 'high-performance' }}
      dpr={[1, tier === 'high' ? 2 : tier === 'med' ? 1.5 : 1]}
      camera={{ position: [0, 0, 14], fov: 50, near: 0.1, far: 250 }}
      frameloop={visible ? 'always' : 'never'}
      style={{ width: '100%', height: '100%', background: '#000000' }}
    >
      <Suspense fallback={null}>
        <CameraRig state={state} />
        <EnergyDecay />
        <SceneSwitcher state={state} realNodes={realNodes} budget={budget} />
        <TransitionBurst triggerKey={state} />
        <EffectComposer multisampling={4}>
          {/* Tight, crisp bloom only on genuinely bright cores — keeps the
              thin orbital lines sharp instead of smearing them into fuzz.
              NO depth-of-field, NO chromatic aberration — the reference
              images are pin-sharp everywhere. */}
          <Bloom
            mipmapBlur
            intensity={0.7}
            luminanceThreshold={0.55}
            luminanceSmoothing={0.15}
            kernelSize={KernelSize.SMALL}
          />
          <Vignette eskil={false} offset={0.12} darkness={0.7} />
          <Noise opacity={0.02} />
        </EffectComposer>
      </Suspense>
    </Canvas>
  )
}

function SceneSwitcher({
  state, realNodes, budget,
}: { state: CorvusState; realNodes: RealNode[]; budget: QualityBudget }) {
  if (state === 'idle')  return <IdleScene  budget={budget} />
  if (state === 'bloom') return <BloomScene budget={budget} />
  return <BrainScene realNodes={realNodes} budget={budget} />
}
