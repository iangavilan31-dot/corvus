// DarkOrb — a dark, dimensional, rim-lit sphere suspended in space.
// NO bloom, NO postprocessing, NO emissive center. The only brightness is a
// thin directional fresnel rim. A faint internal value-noise keeps it from
// reading as a flat black hole. Extremely slow breath. Restrained.

import { Suspense, useEffect, useMemo, useRef } from 'react'
import { Canvas, useFrame } from '@react-three/fiber'
import * as THREE from 'three'
import { ensureMic, sampleAudio, getBands } from './audioAnalyser'
import { sampleHands, getHand } from './handTracker'
import { spatial } from './spatialState'
import SpatialObjects from './SpatialObjects'
import ParallaxCamera from './ParallaxCamera'

// Shared inertial "cognition activity" 0..1 — base level per state plus a
// live lift from voice, eased very slowly so motion feels weighted, never
// reactive-twitchy. Both the orb and the field read this same value.
const field = { act: 0.12, base: 0.12 }

// When the live-camera environment is on, the ambient constellation field
// recedes to a faint trace (no particle wallpaper over the user's room) —
// the webcam + grabbable objects become the experience. Eased, not snapped.
const env = { camTarget: 1, camDim: 1, camOnTarget: 0, camOn: 0 }

// Shared hand-attention state in FIELD WORLD space. The user's hand becomes
// a directed locus of cognition — the field reorganizes toward it. Heavily
// eased (by handTracker) so it drifts, never snaps.
const hand = { x: 0, y: 0, z: -1, present: 0, pinch: 0 }

function ActivityDriver({ base }: { base: number }) {
  useEffect(() => { ensureMic(); field.base = base }, [base])
  useFrame((_, dt) => {
    sampleAudio()
    const target = Math.min(1, field.base + getBands().level * 0.6)
    // Very heavy inertia — cognition builds and fades like a real system
    // interacting over time, never a reactive twitch.
    field.act += (target - field.act) * Math.min(1, dt * 0.55)

    // Hand → world locus. sampleHands() is a cheap no-op until the camera
    // is enabled by the user (CAM mode), so this is always safe to call.
    sampleHands()
    const h = getHand()
    hand.present = h.present
    hand.pinch = h.pinch
    // Map the eased normalized hand into the field's spatial extent. Depth
    // pushes the locus toward/away from the camera.
    hand.x = h.x * 8.5
    hand.y = h.y * 4.8
    hand.z = -1.4 + h.depth * 2.6
  })
  return null
}

const VERT = /* glsl */`
  varying vec3 vNormal;
  varying vec3 vView;
  varying vec3 vPos;
  void main() {
    vec4 mv = modelViewMatrix * vec4(position, 1.0);
    vNormal = normalize(normalMatrix * normal);
    vView   = normalize(-mv.xyz);
    vPos    = position;
    gl_Position = projectionMatrix * mv;
  }
`

const FRAG = /* glsl */`
  precision highp float;
  varying vec3 vNormal;
  varying vec3 vView;
  varying vec3 vPos;
  uniform float uTime;
  uniform float uAct;
  uniform vec3  uRim;
  uniform vec3  uBase;

  vec3 hash3(vec3 p){
    p = vec3(dot(p,vec3(127.1,311.7,74.7)),
             dot(p,vec3(269.5,183.3,246.1)),
             dot(p,vec3(113.5,271.9,124.6)));
    return -1.0 + 2.0*fract(sin(p)*43758.5453);
  }
  float noise(vec3 p){
    vec3 i=floor(p), f=fract(p), u=f*f*(3.0-2.0*f);
    return mix(mix(mix(dot(hash3(i+vec3(0,0,0)),f-vec3(0,0,0)),
                       dot(hash3(i+vec3(1,0,0)),f-vec3(1,0,0)),u.x),
                   mix(dot(hash3(i+vec3(0,1,0)),f-vec3(0,1,0)),
                       dot(hash3(i+vec3(1,1,0)),f-vec3(1,1,0)),u.x),u.y),
               mix(mix(dot(hash3(i+vec3(0,0,1)),f-vec3(0,0,1)),
                       dot(hash3(i+vec3(1,0,1)),f-vec3(1,0,1)),u.x),
                   mix(dot(hash3(i+vec3(0,1,1)),f-vec3(0,1,1)),
                       dot(hash3(i+vec3(1,1,1)),f-vec3(1,1,1)),u.x),u.y),u.z);
  }
  float fbm(vec3 p){ float v=0.0,a=0.5; for(int i=0;i<4;i++){v+=a*noise(p);p*=2.0;a*=0.5;} return v; }

  void main() {
    vec3 N = normalize(vNormal);
    vec3 V = normalize(vView);
    float ndv = max(dot(N, V), 0.0);

    // Thin fresnel rim — the only real light. Firms up slightly with
    // cognition activity but stays hard-capped.
    float fres = pow(1.0 - ndv, 3.2);
    vec3  L    = normalize(vec3(-0.62, -0.46, 0.40));
    float dirw = clamp(dot(N, L) * 0.5 + 0.5, 0.0, 1.0);
    float rim  = fres * (0.26 + dirw * 0.95) * (0.95 + uAct * 0.16);

    // Internal cognition: domain-warped, time-evolving sub-surface structure.
    // Something is happening inside — faint moving filaments / density
    // shifts — but it is value-only, never emissive.
    float t   = uTime * (0.06 + uAct * 0.05);
    vec3  q   = vPos * 1.5 + vec3(t, -t * 0.7, t * 0.4);
    vec3  warp= vec3(fbm(q), fbm(q + 5.2), fbm(q - 3.7));
    // Soft, slow, smooth internal cloud — visibly drifting but LOW contrast
    // and dark, like deep smoke under glass. Not a textured rock.
    float vol  = fbm(vPos * 1.4 + warp * (0.55 + uAct * 0.6) + vec3(t));
    vol  = smoothstep(0.15, 0.85, vol * 0.5 + 0.5);   // soft, no hard edges
    float deep = fbm(vPos * 0.8 - vec3(t * 0.5)) * 0.5 + 0.5;
    // Faint flowing striations — barely-there moving structure, very low amp
    // so the core reads as alive without ever becoming noisy / bright.
    float lat = fbm(vPos * 2.4 + warp * 0.7 + vec3(t * 1.2, -t, t * 0.6));
    lat = 1.0 - abs(lat * 2.0 - 1.0);
    float flow = pow(lat, 3.0) * (0.05 + uAct * 0.06);
    // Kept deliberately dark: a dim navy interior with gentle tonal motion.
    float density = 0.10 + vol * (0.16 + uAct * 0.10) + flow
                  + deep * 0.05;
    vec3 inner = uBase * density * 2.2 * pow(ndv, 1.5);

    vec3 col = inner + uRim * rim;
    // Hard ceiling so it can NEVER become a glowing ball
    col = min(col, vec3(0.74));
    gl_FragColor = vec4(col, 1.0);
  }
`

function OrbMesh() {
  const meshRef = useRef<THREE.Mesh>(null)

  const material = useMemo(() => new THREE.ShaderMaterial({
    vertexShader: VERT,
    fragmentShader: FRAG,
    uniforms: {
      uTime: { value: 0 },
      uAct:  { value: 0 },
      uRim:  { value: new THREE.Color('#6FB8E8') },
      uBase: { value: new THREE.Color('#0B1A2A') },
    },
  }), [])

  useFrame(({ clock }) => {
    const t = clock.elapsedTime
    material.uniforms.uTime.value = t
    material.uniforms.uAct.value = field.act
    if (meshRef.current) {
      // Smaller, heavy, ancient, observant. The orb only anchors — it does
      // not react. Reaction lives entirely in the FIELD. ~26% smaller than
      // before so the environment, not the core, dominates.
      // A clearly-present slow breath (not dead-static) + a faint dual-axis
      // drift so the interior structure visibly turns through the rim light.
      const s = 0.76 + Math.sin(t * 0.42) * 0.018 + field.act * 0.012
      meshRef.current.scale.setScalar(s)
      meshRef.current.rotation.y = t * 0.012
      meshRef.current.rotation.x = Math.sin(t * 0.11) * 0.05
    }
  })

  return (
    <mesh ref={meshRef} material={material}>
      <sphereGeometry args={[1, 96, 96]} />
    </mesh>
  )
}

// ── Organic point shroud ─────────────────────────────────────────────────────
// An irregular, barely-stable intelligence field holding around the orb.
// Mostly faint points + a few brighter nodes + sparse faint structure lines.
// Noise-displaced so the silhouette is never a clean circle. Low opacity,
// extremely slow drift. No bloom / no postprocessing.

const NOISE_GLSL = /* glsl */`
  vec3 hash3(vec3 p){
    p = vec3(dot(p,vec3(127.1,311.7,74.7)),
             dot(p,vec3(269.5,183.3,246.1)),
             dot(p,vec3(113.5,271.9,124.6)));
    return -1.0 + 2.0*fract(sin(p)*43758.5453);
  }
  float vnoise(vec3 p){
    vec3 i=floor(p), f=fract(p), u=f*f*(3.0-2.0*f);
    return mix(mix(mix(dot(hash3(i+vec3(0,0,0)),f-vec3(0,0,0)),
                       dot(hash3(i+vec3(1,0,0)),f-vec3(1,0,0)),u.x),
                   mix(dot(hash3(i+vec3(0,1,0)),f-vec3(0,1,0)),
                       dot(hash3(i+vec3(1,1,0)),f-vec3(1,1,0)),u.x),u.y),
               mix(mix(dot(hash3(i+vec3(0,0,1)),f-vec3(0,0,1)),
                       dot(hash3(i+vec3(1,0,1)),f-vec3(1,0,1)),u.x),
                   mix(dot(hash3(i+vec3(0,1,1)),f-vec3(0,1,1)),
                       dot(hash3(i+vec3(1,1,1)),f-vec3(1,1,1)),u.x),u.y),u.z);
  }
  float fbm3(vec3 p){ float v=0.0,a=0.5; for(int k=0;k<4;k++){v+=a*vnoise(p);p*=2.0;a*=0.5;} return v; }
`

const SHROUD_VERT = /* glsl */`
  attribute float aNode;
  varying float vNode;
  varying float vGlow;
  varying float vMask;
  uniform float uTime;
  uniform float uAct;
  ${NOISE_GLSL}
  void main(){
    vNode = aNode;
    vec3 dir = normalize(position);
    // Lumpier, less-circular silhouette. With cognition the field draws
    // very slightly inward and grows more coherent (less chaotic disp).
    float big = fbm3(position * 0.7  + vec3(uTime * 0.03));
    float n   = fbm3(position * 1.15 + vec3(uTime * 0.05));
    float n2  = fbm3(position * 2.6  - vec3(uTime * 0.035));
    float disp = (big * 0.36 + n * 0.22 + n2 * 0.08) * (1.0 - uAct * 0.28);
    float breath = 1.0 + sin(uTime * 0.45) * 0.016;
    // Wider field that spreads around / behind the orb; still draws inward
    // a little as cognition focuses.
    float radius = mix(1.66, 1.52, uAct);
    vec3 p = (dir * radius + dir * disp) * breath;

    // Evolving region mask — lobes appear / dissolve / reorganize. Idle keeps
    // a quiet-but-present field (not empty); thinking emerges noticeably more.
    vec3 rdom = position * 0.85
              + vec3(uTime * 0.06, -uTime * 0.045, uTime * 0.03)
              + vec3(7.3, -3.1, 2.4);
    float region = fbm3(rdom) + fbm3(rdom * 2.1) * 0.4;
    float lo = mix(-0.02, -0.22, uAct);
    float hi = mix( 0.34,  0.18, uAct);
    vMask = smoothstep(lo, hi, region);

    vGlow = 0.40 + n * 0.55 + uAct * 0.30;
    vec4 mv = modelViewMatrix * vec4(p, 1.0);
    float sz = aNode > 0.5 ? (3.4 + uAct * 1.8) : 1.7;
    float ps = sz * (9.0 / max(-mv.z, 0.1));
    gl_PointSize = clamp(ps, 0.5, 6.0);
    gl_Position = projectionMatrix * mv;
  }
`

const SHROUD_FRAG = /* glsl */`
  precision mediump float;
  varying float vNode;
  varying float vGlow;
  varying float vMask;
  void main(){
    vec2 c = gl_PointCoord - 0.5;
    float d = length(c);
    float a = smoothstep(0.5, 0.0, d);
    vec3 col = vNode > 0.5
      ? vec3(0.60, 0.78, 0.95)        // present node — restrained, no glow
      : vec3(0.32, 0.45, 0.60);       // field point, clearly visible now
    // More present, but still mask-gated so the structure stays broken and
    // partially hidden in darkness. No bloom, flat falloff.
    float base = vNode > 0.5 ? 0.62 : 0.20;
    float alpha = a * base * (0.45 + vGlow * 0.55) * vMask;
    gl_FragColor = vec4(col * (0.7 + vGlow * 0.40), alpha);
  }
`

const LINE_VERT = /* glsl */`
  uniform float uTime;
  uniform float uAct;
  varying float vMask;
  ${NOISE_GLSL}
  void main(){
    vec3 dir = normalize(position);
    float big = fbm3(position * 0.7  + vec3(uTime * 0.03));
    float n   = fbm3(position * 1.15 + vec3(uTime * 0.05));
    float disp = (big * 0.36 + n * 0.22) * (1.0 - uAct * 0.28);
    float breath = 1.0 + sin(uTime * 0.45) * 0.016;
    float radius = mix(1.66, 1.52, uAct);
    vec3 p = (dir * radius + dir * disp) * breath;
    vec3 rdom = position * 0.85
              + vec3(uTime * 0.06, -uTime * 0.045, uTime * 0.03)
              + vec3(7.3, -3.1, 2.4);
    float region = fbm3(rdom) + fbm3(rdom * 2.1) * 0.4;
    // Tighter visible band than the points → lines stay broken / incomplete.
    vMask = smoothstep(mix(0.10, -0.04, uAct), mix(0.40, 0.26, uAct), region);
    gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
  }
`
const LINE_FRAG = /* glsl */`
  precision mediump float;
  uniform float uAct;
  varying float vMask;
  void main(){
    // Partial connective threads — present but never a complete cage.
    float a = (0.035 + uAct * 0.055) * vMask;
    gl_FragColor = vec4(0.32, 0.46, 0.60, a);
  }
`

// ── Cognition field ─────────────────────────────────────────────────────────
// A WIDE, sparse node graph that lives BEHIND the orb (z-biased back, orb
// occludes the part directly behind it). Broken incomplete connections that
// flicker. An outward activation WAVE ripples through it when listening /
// thinking. Idle = faint dormant field. Restrained, no neon, no dense web.

const FIELD_DRIFT = /* glsl */`
  // Identical slow positional drift for points AND lines so edge endpoints
  // stay locked to their nodes while the graph subtly reorganizes.
  vec3 fieldDrift(vec3 pos, float t){
    return vec3(
      fbm3(pos * 0.35 + vec3(t * 0.05, 0.0, 0.0)),
      fbm3(pos * 0.35 + vec3(0.0, t * 0.045, 9.1)),
      fbm3(pos * 0.35 + vec3(4.7, 0.0, t * 0.04))
    ) * 0.30;
  }
`

const FOCI_GLSL = /* glsl */`
  // Three loci of attention that drift very slowly and asymmetrically
  // through hidden space. They are NOT always on — see focusEnv.
  vec3 focusPos(int i, float t){
    if(i==0) return vec3( sin(t*0.041)*5.4 - 1.4, cos(t*0.033)*2.8 + 0.6, -1.2 + sin(t*0.025)*1.4 );
    if(i==1) return vec3( cos(t*0.029)*4.6 + 1.8, sin(t*0.047)*3.2 - 0.4, -2.2 + cos(t*0.022)*1.2 );
    return vec3( sin(t*0.023 + 2.1)*5.8, cos(t*0.037 + 1.0)*2.4 - 1.0, -0.6 + sin(t*0.031)*1.6 );
  }
  // RARE COMPUTATIONAL EVENT envelope. Each focus is dormant most of the
  // time; only occasionally does it build → briefly cohere → fade. The
  // high power makes silence long and coherence brief; staggered periods
  // mean events seldom coincide → "something just happened", not motion.
  float focusEnv(int i, float t){
    float fr = 0.019 + float(i) * 0.0067;            // very slow, distinct
    float ph = float(i) * 2.3;
    float s  = 0.5 + 0.5 * sin(t * fr + ph);
    return pow(s, 7.0);                              // long dormancy, rare swell
  }
  // Attention strength at a point. Tight gaussian → only the immediate
  // neighbourhood of an *active* focus surfaces. uAct sharpens & amplifies
  // events (organization), it does not raise the global floor.
  float focusAct(vec3 pos, float t, float uAct){
    float a = 0.0;
    for(int i=0;i<3;i++){
      vec3  f   = focusPos(i, t);
      float d2  = dot(pos - f, pos - f);
      float env = focusEnv(i, t) * (0.5 + uAct * 0.95);
      a += env * exp(-d2 * 0.15);
    }
    return clamp(a, 0.0, 1.3);
  }
  // Hidden structural hierarchy — time-independent. Some regions are
  // inherently computationally dense, others near-dormant. A fixed but
  // never-fully-revealed topology underneath the temporary events.
  float regionDensity(vec3 pos){
    float d = fbm3(pos * 0.16 + vec3(11.0, -4.0, 7.0));
    return smoothstep(-0.14, 0.36, d);               // 0 dormant … 1 dense
  }
`

const NODE_VERT = /* glsl */`
  attribute float aNode;
  attribute float aRing;
  attribute float aSeed;
  varying float vAct;
  varying float vNode;
  varying float vMask;
  varying vec2  vNdc;
  uniform float uTime;
  uniform float uAct;
  uniform vec3  uHand;
  uniform float uHandA;
  uniform float uHandP;
  ${NOISE_GLSL}
  ${FIELD_DRIFT}
  ${FOCI_GLSL}
  void main(){
    vNode = aNode;
    vec3 p = position + fieldDrift(position, uTime);
    // Slow large-scale region mask drifting through space — whole areas of
    // the field rise out of and sink back into darkness over ~tens of
    // seconds, so structures feel temporary, not a fixed lattice.
    float reg = fbm3(position * 0.22 + vec3(uTime * 0.035, -uTime * 0.027, uTime * 0.02));
    vMask = smoothstep(-0.18, 0.30, reg);
    // Hidden hierarchy + rare events. Dormant regions sink almost to
    // nothing; dense regions hold a faint coherent presence; light only
    // truly surfaces where an event is happening. No global brightness.
    float dens = regionDensity(position);
    dens = pow(dens, 1.3);                             // sharpen dense vs dormant
    float foc  = focusAct(position, uTime, uAct);
    // The user's hand is a directed locus of cognition: the field awakens
    // toward it. Pinch tightens & intensifies the focus (grasping a region
    // into coherence). Heavily eased upstream so it drifts, never snaps.
    if (uHandA > 0.001) {
      vec3 hd = position - uHand;
      float spreadR = mix(0.085, 0.42, uHandP);          // pinch → tighter
      foc += uHandA * (0.85 + uHandP * 1.05) * exp(-dot(hd, hd) * spreadR);
    }
    float wave = sin(aRing * 7.0 - uTime * 0.9 + aSeed * 6.2831) * 0.5 + 0.5;
    // Persistent structural floor: dormant regions ~dark, dense regions hold
    // a clearly-perceptible coherent presence even at rest (the hidden
    // topology). Events surge brightly ON TOP of this.
    float floorA = mix(0.03, 0.38, dens) + sin(uTime * 0.22 + aSeed * 6.2831) * 0.02;
    vAct = max(floorA, foc * (0.6 + dens * 0.8) + uAct * dens * 0.20);
    vec4 mv = modelViewMatrix * vec4(p, 1.0);
    // Anchor nodes in dense regions read as cluster cores.
    float sz = (aNode > 0.5 ? 5.0 : 2.8) + vAct * 3.2 + (aNode > 0.5 ? dens * 2.0 : dens * 0.8);
    gl_PointSize = clamp(sz * (240.0 / max(-mv.z, 0.1)), 0.8, 11.0);
    gl_Position = projectionMatrix * mv;
    vNdc = gl_Position.xy / gl_Position.w;
  }
`
const NODE_FRAG = /* glsl */`
  precision highp float;
  varying float vAct;
  varying float vNode;
  varying float vMask;
  varying vec2  vNdc;
  uniform float uDim;
  uniform float uCam;
  void main(){
    vec2 c = gl_PointCoord - 0.5;
    float d = length(c);
    // Crisp node — a small solid core with a tight faint halo. NOT a wide
    // soft blur (that read as "blurry dust").
    float core = 1.0 - smoothstep(0.15, 0.25, d);
    float halo = (1.0 - smoothstep(0.25, 0.46, d)) * 0.20;
    float s = core + halo;
    if (s <= 0.002) discard;
    vec3 col = vNode > 0.5 ? vec3(0.66,0.83,0.99) : vec3(0.42,0.57,0.74);
    float base = vNode > 0.5 ? 1.0 : 0.60;
    // Region mask keeps a faint floor (never fully gone) but lets whole
    // areas sink into darkness — temporary, partially-hidden structure.
    float m = 0.40 + vMask * 0.60;
    float alpha = s * base * (0.6 + vAct * 1.2) * m;
    // In CAM mode keep the field around the EDGES — never on the user's
    // face/body in the centre of the frame.
    float edge = smoothstep(0.34, 0.92, length(vNdc));
    alpha *= mix(1.0, edge, uCam);
    gl_FragColor = vec4(col, alpha * uDim);
  }
`
const EDGE_VERT = /* glsl */`
  attribute float aRing;
  attribute float aSeed;
  attribute float aEnd;
  varying float vAct;
  varying float vMask;
  varying float vEnd;
  varying float vFoc;
  varying float vDens;
  varying vec2  vNdc;
  uniform float uTime;
  uniform float uAct;
  uniform vec3  uHand;
  uniform float uHandA;
  uniform float uHandP;
  ${NOISE_GLSL}
  ${FIELD_DRIFT}
  ${FOCI_GLSL}
  void main(){
    vec3 p = position + fieldDrift(position, uTime);
    float reg = fbm3(position * 0.22 + vec3(uTime * 0.035, -uTime * 0.027, uTime * 0.02));
    vMask = smoothstep(-0.10, 0.34, reg);
    float wave = sin(aRing * 7.0 - uTime * 0.9 + aSeed * 6.2831) * 0.5 + 0.5;
    // Broken / incomplete: a slowly-evolving per-edge gate so links exist
    // only intermittently and never form a complete cage.
    float flick = step(0.46, fbm3(vec3(aSeed * 11.0, uTime * 0.28, 0.0)) + 0.5);
    // Pathways form ONLY where an event is currently happening, then
    // dissolve as attention moves on — temporary structure, not a web.
    float efoc = focusAct(position, uTime, uAct);
    if (uHandA > 0.001) {
      vec3 hd = position - uHand;
      float spreadR = mix(0.085, 0.42, uHandP);
      efoc += uHandA * (0.85 + uHandP * 1.05) * exp(-dot(hd, hd) * spreadR);
    }
    vFoc = clamp(efoc, 0.0, 1.0);
    vDens = pow(regionDensity(position), 1.3);         // hidden topology
    vEnd = aEnd;                                       // 0→1 along the link
    // Almost invisible at rest; presence comes from the event, not idle.
    vAct = max(0.04 + wave * 0.04, uAct * (0.18 + wave * 0.6)) * flick;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(p, 1.0);
    vNdc = gl_Position.xy / gl_Position.w;
  }
`
const EDGE_FRAG = /* glsl */`
  precision highp float;
  varying float vAct;
  varying float vMask;
  varying float vEnd;
  varying float vFoc;
  varying float vDens;
  varying vec2  vNdc;
  uniform float uTime;
  uniform float uAct;
  uniform float uDim;
  uniform float uCam;
  void main(){
    // Signal travels faster when cognition rises — thinking = organization,
    // not more particles.
    float ph  = fract(uTime * (0.24 + uAct * 0.55) + vFoc * 1.7);
    float sig = exp(-pow((vEnd - ph) * 7.0, 2.0));
    float foc = vFoc * vFoc;                           // sharpen localization
    // Edges ONLY exist inside clusters (by construction), so every link is
    // faintly present — the barely-readable hidden topology you sense even
    // at rest. Density only emphasises it. Rare bright travelling signals
    // surge on top when an event fires.
    float skeleton = 0.14 + vDens * 0.13;
    float event    = sig * 0.34 * foc + uAct * (0.06 + vDens * 0.09);
    float a = skeleton * (0.6 + 0.4 * vMask) + event;
    float edge = smoothstep(0.34, 0.92, length(vNdc));
    a *= mix(1.0, edge, uCam);
    gl_FragColor = vec4(0.40, 0.56, 0.72, a * uDim);
  }
`

function CognitionField() {
  const { ptsGeom, lineGeom } = useMemo(() => {
    // Deterministic node cloud — WIDE in x/y, biased BEHIND the orb in z.
    let s = 9173
    const rnd = () => { s = (s * 9301 + 49297) % 233280; return s / 233280 }
    // Asymmetric, cluster-seeded distribution that spans the environment.
    // A handful of off-centre cluster cores; most nodes gather loosely
    // around them (sparse temporary structures), a minority scatter wide.
    // Four asymmetric cluster cores at varied distances — different sizes &
    // populations so the field has hierarchy (some dense, some sparse), not
    // an even spray. Kept mostly on-screen so they read as distinct groups.
    // Spread WIDE across the whole environment (no bounding "box") — cores
    // pushed out toward the frame edges & corners, asymmetric, with very
    // different populations so hierarchy reads (dense vs sparse vs lonely).
    const clusters = [
      { c: new THREE.Vector3(-8.4,  3.6, -1.0), pop: 0.19, spread: 1.25 }, // big, far-left
      { c: new THREE.Vector3( 8.0, -3.0, -2.4), pop: 0.17, spread: 1.05 }, // mid, far-right
      { c: new THREE.Vector3(-5.0, -3.8, -0.5), pop: 0.13, spread: 0.80 }, // tight, low-left
      { c: new THREE.Vector3( 5.0,  4.0, -3.0), pop: 0.11, spread: 1.45 }, // loose, high-right
      { c: new THREE.Vector3(-1.6,  0.6,  0.5), pop: 0.15, spread: 0.95 }, // near, off-centre
      { c: new THREE.Vector3( 2.2, -4.8, -1.6), pop: 0.09, spread: 0.70 }, // small, bottom
      { c: new THREE.Vector3(-9.4, -1.2, -3.4), pop: 0.09, spread: 1.10 }, // faint, deep-left
      { c: new THREE.Vector3( 9.2,  1.4, -1.2), pop: 0.07, spread: 0.85 }, // faint, deep-right
    ]
    const N = 240
    const P: THREE.Vector3[] = []
    const seed: number[] = []
    for (let i = 0; i < N; i++) {
      let p: THREE.Vector3
      const roll = rnd()
      if (roll < 0.86) {
        // Clustered — pick a core weighted by its population so clusters
        // genuinely differ in density (hierarchy).
        let r = rnd(), pick = clusters[0]
        for (const cl of clusters) { if (r < cl.pop) { pick = cl; break } r -= cl.pop }
        const sp = pick.spread * (0.35 + Math.pow(rnd(), 0.8) * 0.9)
        p = new THREE.Vector3(
          pick.c.x + (rnd() - 0.5) * sp * 2.0,
          pick.c.y + (rnd() - 0.5) * sp * 1.7,
          pick.c.z + (rnd() - 0.5) * sp * 1.3,
        )
      } else {
        // Sparse scatter — a few lonely fragments far from any cluster
        const a = rnd() * Math.PI * 2
        const rr = 4.0 + Math.pow(rnd(), 0.5) * 6.5
        p = new THREE.Vector3(
          Math.cos(a) * rr,
          (rnd() - 0.5) * 8.5,
          -0.3 - Math.pow(rnd(), 0.8) * 3.0 + Math.sin(a) * rr * 0.12,
        )
      }
      P.push(p)
      seed.push(rnd())
    }
    const maxR = Math.max(...P.map(p => p.length()))

    const count = P.length
    const posA  = new Float32Array(count * 3)
    const nodeA = new Float32Array(count)
    const ringA = new Float32Array(count)
    const seedA = new Float32Array(count)
    P.forEach((p, i) => {
      posA[i*3] = p.x; posA[i*3+1] = p.y; posA[i*3+2] = p.z
      nodeA[i] = rnd() > 0.72 ? 1 : 0           // ~28% brighter anchor nodes
      ringA[i] = p.length() / maxR              // 0 center → 1 outer (wave)
      seedA[i] = seed[i]
    })
    const pg = new THREE.BufferGeometry()
    pg.setAttribute('position', new THREE.BufferAttribute(posA, 3))
    pg.setAttribute('aNode', new THREE.BufferAttribute(nodeA, 1))
    pg.setAttribute('aRing', new THREE.BufferAttribute(ringA, 1))
    pg.setAttribute('aSeed', new THREE.BufferAttribute(seedA, 1))

    // Sparse broken edges: nearest-1..2 neighbours, kept ~55% by hash.
    const lp: number[] = [], lr: number[] = [], ls: number[] = [], le: number[] = []
    for (let i = 0; i < count; i++) {
      const di: { j: number; d: number }[] = []
      for (let j = 0; j < count; j++) {
        if (i === j) continue
        di.push({ j, d: P[i].distanceTo(P[j]) })
      }
      di.sort((a, b) => a.d - b.d)
      const links = 1 + (((i * 37) % 10) < 4 ? 1 : 0)   // mostly 1, some 2
      for (let k = 0; k < links; k++) {
        const j = di[k].j
        if (j < i) continue                              // dedupe
        if (di[k].d > 2.6) continue                      // no long spans
        const keep = ((Math.sin((i * 12.9 + j * 78.2)) * 43758.5) % 1 + 1) % 1
        if (keep > 0.55) continue                        // broken / incomplete
        const eSeed = (seed[i] + seed[j]) * 0.5
        ;[i, j].forEach((idx, e) => {
          lp.push(P[idx].x, P[idx].y, P[idx].z)
          lr.push(P[idx].length() / maxR)
          ls.push(eSeed)
          le.push(e)                                   // 0 = start, 1 = end
        })
      }
    }
    const lg = new THREE.BufferGeometry()
    lg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(lp), 3))
    lg.setAttribute('aRing', new THREE.BufferAttribute(new Float32Array(lr), 1))
    lg.setAttribute('aSeed', new THREE.BufferAttribute(new Float32Array(ls), 1))
    lg.setAttribute('aEnd', new THREE.BufferAttribute(new Float32Array(le), 1))

    return { ptsGeom: pg, lineGeom: lg }
  }, [])

  const pointsMaterial = useMemo(() => new THREE.ShaderMaterial({
    vertexShader: NODE_VERT, fragmentShader: NODE_FRAG,
    uniforms: {
      uTime: { value: 0 }, uAct: { value: 0 }, uDim: { value: 1 }, uCam: { value: 0 },
      uHand: { value: new THREE.Vector3() }, uHandA: { value: 0 }, uHandP: { value: 0 },
    },
    transparent: true, depthWrite: false,            // orb (opaque) occludes → behind
  }), [])
  const linesMaterial = useMemo(() => new THREE.ShaderMaterial({
    vertexShader: EDGE_VERT, fragmentShader: EDGE_FRAG,
    uniforms: {
      uTime: { value: 0 }, uAct: { value: 0 }, uDim: { value: 1 }, uCam: { value: 0 },
      uHand: { value: new THREE.Vector3() }, uHandA: { value: 0 }, uHandP: { value: 0 },
    },
    transparent: true, depthWrite: false,
  }), [])

  useFrame(({ clock }, dt) => {
    const t = clock.elapsedTime
    const a = field.act
    env.camDim += (env.camTarget - env.camDim) * Math.min(1, dt * 1.6)
    env.camOn += (env.camOnTarget - env.camOn) * Math.min(1, dt * 1.6)
    const pu = pointsMaterial.uniforms
    const lu = linesMaterial.uniforms
    pu.uTime.value = t; pu.uAct.value = a; pu.uDim.value = env.camDim; pu.uCam.value = env.camOn
    lu.uTime.value = t; lu.uAct.value = a; lu.uDim.value = env.camDim; lu.uCam.value = env.camOn
    ;(pu.uHand.value as THREE.Vector3).set(hand.x, hand.y, hand.z)
    ;(lu.uHand.value as THREE.Vector3).set(hand.x, hand.y, hand.z)
    pu.uHandA.value = hand.present
    lu.uHandA.value = hand.present
    pu.uHandP.value = hand.pinch
    lu.uHandP.value = hand.pinch
  })

  return (
    <group>
      <lineSegments geometry={lineGeom} material={linesMaterial} />
      <points geometry={ptsGeom} material={pointsMaterial} />
    </group>
  )
}

// ── Grabbable spatial memory cluster ────────────────────────────────────────
// A coherent, dimensional object (not a flat card) you can physically PINCH
// and move with your hand. Warm/cool mixed glow. Pinch to grab, drag to move,
// release and it settles back with weighted inertia.

const CLUSTER_VERT = /* glsl */`
  precision highp float;
  attribute float aSeed;
  attribute float aWarm;
  attribute float aCore;
  varying float vSeed;
  varying float vWarm;
  varying float vCore;
  uniform float uTime;
  uniform float uGrab;
  void main(){
    vSeed = aSeed; vWarm = aWarm; vCore = aCore;
    vec3 p = position;
    // gentle internal life — slow orbital breathing of the cloud
    float br = 1.0 + sin(uTime * 0.6 + aSeed * 6.2831) * 0.04;
    p *= br * (1.0 + uGrab * 0.10);
    vec4 mv = modelViewMatrix * vec4(p, 1.0);
    float sz = (aCore > 0.5 ? 6.0 : 3.0) + uGrab * 2.5;
    gl_PointSize = clamp(sz * (250.0 / max(-mv.z, 0.1)), 1.0, 16.0);
    gl_Position = projectionMatrix * mv;
  }
`
const CLUSTER_FRAG = /* glsl */`
  precision highp float;
  varying float vSeed;
  varying float vWarm;
  varying float vCore;
  uniform float uTime;
  uniform float uGrab;
  uniform float uHover;
  void main(){
    vec2 c = gl_PointCoord - 0.5;
    float d = length(c);
    float core = 1.0 - smoothstep(0.12, 0.30, d);
    float halo = (1.0 - smoothstep(0.30, 0.5, d)) * 0.35;
    float s = core + halo;
    if (s <= 0.003) discard;
    vec3 warm = vec3(0.95, 0.66, 0.36);                // amber
    vec3 cool = vec3(0.46, 0.74, 0.98);                // cyan
    vec3 col = mix(cool, warm, vWarm);
    float tw = 0.6 + 0.4 * sin(uTime * 1.4 + vSeed * 6.2831);
    float lift = 0.42 + vCore * 0.5 + uHover * 0.18 + uGrab * 0.45;
    float a = s * lift * (0.55 + tw * 0.6);
    gl_FragColor = vec4(col, a);
  }
`

function MemoryCluster() {
  const groupRef = useRef<THREE.Group>(null)
  const pos = useRef(new THREE.Vector3(3.0, 0.7, 0.6))
  const vel = useRef(new THREE.Vector3())
  const rest = useMemo(() => new THREE.Vector3(3.0, 0.7, 0.6), [])
  const grabbed = useRef(false)
  const grabEase = useRef(0)
  const hoverEase = useRef(0)

  const geom = useMemo(() => {
    let s = 4127
    const rnd = () => { s = (s * 9301 + 49297) % 233280; return s / 233280 }
    const N = 90
    const posA = new Float32Array(N * 3)
    const seedA = new Float32Array(N)
    const warmA = new Float32Array(N)
    const coreA = new Float32Array(N)
    for (let i = 0; i < N; i++) {
      // soft ellipsoidal blob, denser core
      const r = 0.18 + Math.pow(rnd(), 0.65) * 0.62
      const a = rnd() * Math.PI * 2
      const b = Math.acos(2 * rnd() - 1)
      posA[i*3]   = Math.sin(b) * Math.cos(a) * r * 1.05
      posA[i*3+1] = Math.sin(b) * Math.sin(a) * r * 0.88
      posA[i*3+2] = Math.cos(b) * r * 0.95
      seedA[i] = rnd()
      warmA[i] = rnd() < 0.45 ? 1 : 0          // mixed warm/cool
      coreA[i] = r < 0.34 && rnd() < 0.5 ? 1 : 0
    }
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.BufferAttribute(posA, 3))
    g.setAttribute('aSeed', new THREE.BufferAttribute(seedA, 1))
    g.setAttribute('aWarm', new THREE.BufferAttribute(warmA, 1))
    g.setAttribute('aCore', new THREE.BufferAttribute(coreA, 1))
    return g
  }, [])

  const mat = useMemo(() => new THREE.ShaderMaterial({
    vertexShader: CLUSTER_VERT, fragmentShader: CLUSTER_FRAG,
    uniforms: { uTime: { value: 0 }, uGrab: { value: 0 }, uHover: { value: 0 } },
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
  }), [])

  useFrame(({ clock }, dt) => {
    const t = clock.elapsedTime
    const d = Math.min(0.05, dt)
    const hv = new THREE.Vector3(hand.x, hand.y, hand.z)
    const near = pos.current.distanceTo(hv)
    const present = hand.present > 0.5
    const hovering = present && near < 1.7

    // grab / release transitions
    if (!grabbed.current && hovering && hand.pinch > 0.62) grabbed.current = true
    if (grabbed.current && (hand.pinch < 0.40 || hand.present < 0.35)) grabbed.current = false

    if (grabbed.current) {
      // follow the hand with weight; capture velocity for release inertia
      const target = hv
      const next = pos.current.clone().lerp(target, 1 - Math.pow(0.0009, d))
      vel.current.copy(next).sub(pos.current).multiplyScalar(1 / d)
      pos.current.copy(next)
    } else {
      // free flight → inertial decay + soft spring back to rest anchor
      pos.current.addScaledVector(vel.current, d)
      const spring = rest.clone().sub(pos.current).multiplyScalar(2.4 * d)
      vel.current.add(spring)
      vel.current.multiplyScalar(Math.pow(0.18, d))   // heavy damping
    }

    grabEase.current += ((grabbed.current ? 1 : 0) - grabEase.current) * Math.min(1, d * 6)
    hoverEase.current += ((hovering ? 1 : 0) - hoverEase.current) * Math.min(1, d * 5)
    spatial.hovering = hovering
    spatial.grabbed = grabbed.current

    if (groupRef.current) {
      groupRef.current.position.copy(pos.current)
      // idle drift + slow self-rotation so it reads as a living object
      groupRef.current.rotation.y = t * 0.10
      groupRef.current.rotation.x = Math.sin(t * 0.17) * 0.12
      if (!grabbed.current) groupRef.current.position.y += Math.sin(t * 0.7) * 0.03
    }
    mat.uniforms.uTime.value = t
    mat.uniforms.uGrab.value = grabEase.current
    mat.uniforms.uHover.value = hoverEase.current
  })

  return (
    <group ref={groupRef}>
      <points geometry={geom} material={mat} />
    </group>
  )
}

// base: resting cognition level per state (idle .12 / listening .42 /
// thinking .72). Voice adds a live, heavily-eased lift on top.
export default function DarkOrb({ base = 0.12, cam = false }: { base?: number; cam?: boolean }) {
  env.camTarget = cam ? 0.15 : 1   // far more restrained — the room is the star
  env.camOnTarget = cam ? 1 : 0
  return (
    <Canvas
      gl={{
        antialias: true, alpha: true,
        powerPreference: 'high-performance',   // request the discrete-GPU path
        stencil: false,                        // never used — skip the buffer
      }}
      dpr={[1, 1.75]}   /* 2× DPR quadruples fill cost for invisible gain here */
      camera={{ position: [0, 0, 8.6], fov: 54, near: 0.1, far: 48 }}
      style={{ width: '100%', height: '100%', background: 'transparent' }}
      onCreated={({ gl, scene }) => {
        scene.background = null
        gl.setClearColor(0x000000, 0)
        gl.setClearAlpha(0)
      }}
    >
      <Suspense fallback={null}>
        <ActivityDriver base={base} />
        {/* CAM mode: no sphere, no default object — just me + sparse field
            + summonable holographic spatial objects */}
        {!cam && <OrbMesh />}
        <CognitionField />
        {!cam && <MemoryCluster />}
        <SpatialObjects />
        {/* Head-coupled parallax — the "portal" effect that makes 3D feel real */}
        {cam && <ParallaxCamera />}
      </Suspense>
    </Canvas>
  )
}
