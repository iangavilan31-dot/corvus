// AudioReactiveCore — a living icosahedron that distorts in real-time to the
// user's microphone. This is the technique behind every "AI voice orb" demo:
//   mic -> Web Audio AnalyserNode -> frequency bands -> shader vertex displacement
//
// Bass  -> large slow swells of the whole surface
// Mids  -> medium ripples
// Treble-> fine high-frequency shimmer
//
// No video, no static image. It is genuinely alive — it reacts the instant
// you speak. Falls back to a gentle idle breathing pulse when the mic is
// silent or permission is denied.

import { useEffect, useMemo, useRef } from 'react'
import { useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { ensureMic, sampleAudio, getBands } from './audioAnalyser'

// ── Vertex displacement shader (simplex-ish noise scaled by audio) ───────────

const CORE_VERT = /* glsl */`
  uniform float uTime;
  uniform float uBass;
  uniform float uMid;
  uniform float uTreble;
  varying vec3  vNormal;
  varying float vDisp;

  // 3D noise
  vec3 hash3(vec3 p){
    p = vec3(dot(p,vec3(127.1,311.7,74.7)),
             dot(p,vec3(269.5,183.3,246.1)),
             dot(p,vec3(113.5,271.9,124.6)));
    return -1.0+2.0*fract(sin(p)*43758.5453);
  }
  float noise(vec3 p){
    vec3 i=floor(p); vec3 f=fract(p);
    vec3 u=f*f*(3.0-2.0*f);
    return mix(mix(mix(dot(hash3(i+vec3(0,0,0)),f-vec3(0,0,0)),
                       dot(hash3(i+vec3(1,0,0)),f-vec3(1,0,0)),u.x),
                   mix(dot(hash3(i+vec3(0,1,0)),f-vec3(0,1,0)),
                       dot(hash3(i+vec3(1,1,0)),f-vec3(1,1,0)),u.x),u.y),
               mix(mix(dot(hash3(i+vec3(0,0,1)),f-vec3(0,0,1)),
                       dot(hash3(i+vec3(1,0,1)),f-vec3(1,0,1)),u.x),
                   mix(dot(hash3(i+vec3(0,1,1)),f-vec3(0,1,1)),
                       dot(hash3(i+vec3(1,1,1)),f-vec3(1,1,1)),u.x),u.y),u.z);
  }
  float fbm(vec3 p){
    float v=0.0, a=0.5;
    for(int i=0;i<4;i++){ v+=a*noise(p); p*=2.0; a*=0.5; }
    return v;
  }

  void main(){
    vNormal = normal;
    // Mostly smooth sphere — displacement is SUBTLE so it reads as a
    // brilliant pulsing orb, not a bumpy faceted ball. Voice still drives it.
    float slow  = fbm(normal * 1.6 + uTime * 0.2);
    float fast  = fbm(normal * 3.2 - uTime * 0.45);
    float disp  = slow * (0.03 + uBass * 0.55)
                + fast * (0.015 + uMid * 0.3)
                + uTreble * 0.12 * fbm(normal * 6.0 + uTime);
    // Very gentle idle breathing
    disp += sin(uTime * 0.8) * 0.02;
    vDisp = disp;
    vec3 displaced = position + normal * disp;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(displaced, 1.0);
  }
`

const CORE_FRAG = /* glsl */`
  precision mediump float;
  varying vec3  vNormal;
  varying float vDisp;
  uniform float uLevel;
  uniform vec3  uColorA;
  uniform vec3  uColorB;

  void main(){
    // Subtle living shimmer designed to be screen-blended OVER an already
    // painted orb. Mostly transparent/dim at rest; the voice ripple + a
    // faint rim is what the user actually perceives. Never a white blob.
    float facing = abs(vNormal.z);              // 1 center, 0 rim
    float core = pow(facing, 2.2);
    vec3 col = mix(uColorA, uColorB, facing);
    col = mix(col, vec3(1.0), core * 0.25);     // gentle warm center, not white
    float rim = pow(1.0 - facing, 2.4);
    col += rim * uColorB * (0.25 + uLevel * 1.1);
    // Dim at rest, lifts when speaking
    col *= 0.32 + uLevel * 1.3;
    // Alpha: edges fade so it melts into the painted glow instead of a disc
    float alpha = (0.22 + core * 0.35 + rim * 0.25 + uLevel * 0.4);
    gl_FragColor = vec4(col, alpha);
  }
`

interface Props {
  scale?: number
  position?: [number, number, number]
  colorA?: string
  colorB?: string
  detail?: number
}

export default function AudioReactiveCore({
  scale = 1,
  position = [0, 0, 0],
  colorA = '#1A4E8C',
  colorB = '#BFE6FF',
  detail = 5,
}: Props) {
  const meshRef = useRef<THREE.Mesh>(null)
  const wireRef = useRef<THREE.LineSegments>(null)

  useEffect(() => { ensureMic() }, [])

  const material = useMemo(() => new THREE.ShaderMaterial({
    vertexShader: CORE_VERT,
    fragmentShader: CORE_FRAG,
    uniforms: {
      uTime:   { value: 0 },
      uBass:   { value: 0 },
      uMid:    { value: 0 },
      uTreble: { value: 0 },
      uLevel:  { value: 0 },
      uColorA: { value: new THREE.Color(colorA) },
      uColorB: { value: new THREE.Color(colorB) },
    },
    transparent: true,
    depthWrite: false,
    blending: THREE.AdditiveBlending,
  }), [colorA, colorB])

  const wireMaterial = useMemo(() => new THREE.ShaderMaterial({
    vertexShader: CORE_VERT,
    fragmentShader: /* glsl */`
      precision mediump float;
      varying float vDisp;
      uniform float uLevel;
      void main(){
        // Very faint — only becomes visible when the user speaks, so the
        // orb stays a smooth glow at rest instead of a wire golf-ball.
        float b = 0.15 + vDisp * 1.2 + uLevel * 1.4;
        gl_FragColor = vec4(vec3(0.7, 0.9, 1.0) * b, (0.06 + uLevel * 0.5));
      }
    `,
    uniforms: {
      uTime:   { value: 0 },
      uBass:   { value: 0 },
      uMid:    { value: 0 },
      uTreble: { value: 0 },
      uLevel:  { value: 0 },
      uColorA: { value: new THREE.Color(colorA) },
      uColorB: { value: new THREE.Color(colorB) },
    },
    transparent: true,
    blending: THREE.AdditiveBlending,
    depthWrite: false,
  }), [colorA, colorB])

  const geom = useMemo(() => new THREE.IcosahedronGeometry(1, detail), [detail])
  const wireGeom = useMemo(() => new THREE.IcosahedronGeometry(1.04, detail), [detail])

  useFrame(({ clock }) => {
    sampleAudio()
    const b = getBands()
    const t = clock.elapsedTime
    const set = (m: THREE.ShaderMaterial) => {
      m.uniforms.uTime.value   = t
      m.uniforms.uBass.value   = b.bass
      m.uniforms.uMid.value    = b.mid
      m.uniforms.uTreble.value = b.treble
      m.uniforms.uLevel.value  = b.level
    }
    set(material)
    set(wireMaterial)
    if (meshRef.current) {
      meshRef.current.rotation.y = t * 0.08
      meshRef.current.rotation.x = Math.sin(t * 0.05) * 0.15
    }
    if (wireRef.current) {
      wireRef.current.rotation.copy(meshRef.current!.rotation)
    }
  })

  return (
    <group position={position} scale={scale}>
      <mesh ref={meshRef} geometry={geom} material={material} />
      <lineSegments ref={wireRef} geometry={new THREE.WireframeGeometry(wireGeom)} material={wireMaterial} />
    </group>
  )
}

// Re-export for legacy callers
export { getBands as getAudioBands } from './audioAnalyser'
