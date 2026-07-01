// CORVUS SpatialObjects — holographic 3D objects you can SUMMON into your
// room (CAM mode) and physically grab/rotate/scale with your hands.
//
//   say  "summon a brain" / "spawn a globe" / "give me a cube"
//   →   the object appears floating where your hand is, holographic.
//   pinch one hand over it → translate.
//   pinch with BOTH hands → rotate (left/right hand vector) + scale (spread).
//   throw fast on release → it dissolves out.
//
// Lives inside DarkOrb's R3F Canvas (same world as the cognition field).

import { useEffect, useMemo, useRef, useState } from 'react'
import { useFrame, useThree } from '@react-three/fiber'
import { Html } from '@react-three/drei'
import * as THREE from 'three'
import { getHand, getHandB, getSkeleton } from './handTracker'

// tiny force-render hook (objects list is mutated outside React)
function useTick(): [number, () => void] {
  const [n, setN] = useState(0)
  return [n, () => setN(x => x + 1)]
}

export type SpatialType = 'brain' | 'globe' | 'cube' | 'sphere' | 'torus' | 'memory' | 'sim'
// Simulation Mode: abstract ideas → manipulatable spatial reality.
export type SimKind = 'wave' | 'projectile' | 'orbit' | 'graph' | 'vectors' | 'dna' | 'market'
export type SpatialMode = 'free' | 'stretch' | 'rotate' | 'pluck'

interface SObj {
  id: number
  type: SpatialType
  pos: THREE.Vector3
  vel: THREE.Vector3
  quat: THREE.Quaternion
  spin: THREE.Vector3         // angular velocity (Euler)
  scale: number
  born: number
  dying: boolean
  dyingSince?: number
  // grab state
  grab: 'free' | 'one' | 'two'
  off: THREE.Vector3
  hover?: number              // 0..1 hand-approach proximity (drives handle glow + lean)
  handLean?: THREE.Vector3    // small world offset the handle leans toward the finger
  simKind?: SimKind           // for type==='sim': which simulation to render
  simLabel?: string           // human label shown under the sim
  rotLast?: { ang: number; x: number; y: number }  // last hand pose during rotate (incremental)
  memId?: string              // memory: id of the real Obsidian note
  memText?: string            // memory: the real note body (fetched on pluck)
  memDay?: string             // memory: the day it's from
  memLoading?: boolean        // memory: content fetch in flight
  memTags?: string[]          // memory: tags
  memConns?: { id: string; title: string; cluster?: string; score?: number; reason?: string }[]
  memConnCount?: number
  baseSpan: number
  baseScale: number
  baseAngle: number
  baseQuat: THREE.Quaternion
  // brain-only: world-space cache of every particle, refreshed when grabbed/
  // not moving, used for "pluck a memory"
  brainLocal?: Float32Array
  // sticky gesture variant for the current stretch session — locked on
  // engage so a single hand drop-out doesn't make the object jitter.
  variant?: 'one-hand' | 'two-hand'
  // memory orbs carry the title of the actual Obsidian note they were
  // plucked from, so the user knows what they're holding.
  label?: string
  // brain-only: the scale it had before a spotlight zoomed it (restored on clear)
  spotBase?: number
}

let uid = 1
const objects: SObj[] = []
const listeners = new Set<() => void>()

// Active interaction mode (voice-set). When non-free, the next hand motions
// definitively do that action on the focused object — far more reliable
// than guessing intent from raw pinch state.
const mode: { kind: SpatialMode; since: number } = { kind: 'free', since: 0 }
export function setSpatialMode(k: SpatialMode) {
  // On EVERY mode change, clear the focused object's engagement state so the
  // new mode re-engages from scratch. Without this, switching rotate→stretch
  // reused stale baselines (stretch broke / object collapsed).
  const o = focusedObject()
  if (o) { o.grab = 'free'; o.variant = undefined; o.rotLast = undefined; o.baseAngle = 0 }
  mode.kind = k
  mode.since = performance.now()
}
export function getSpatialMode(): SpatialMode { return mode.kind }
export function getFocusedScale(): number {
  const o = focusedObject(); return o ? o.scale : 1
}
// Voice scale nudge — "bigger / smaller / way bigger" on the focused object,
// no hand gesture needed. Returns true if there was an object to scale.
export function nudgeFocusedScale(mul: number): boolean {
  const o = focusedObject()
  if (!o) return false
  o.scale = Math.max(0.4, Math.min(20, o.scale * mul))
  return true
}
// Focus = the OBJECT the user means (brain/globe/cube/sphere/torus). Plucked
// memories are NEVER auto-focused — they'd steal focus from the brain you're
// actually trying to stretch. Returns the most recent real object.
function focusedObject(): SObj | null {
  for (let i = objects.length - 1; i >= 0; i--) {
    const o = objects[i]
    if (o.dying || o.type === 'memory') continue
    return o
  }
  // fallback: nothing real → most recent of anything
  for (let i = objects.length - 1; i >= 0; i--) {
    if (!objects[i].dying) return objects[i]
  }
  return null
}

// ── Semantic categories of the brain ──────────────────────────────────────
// Each category occupies a region of the brain ellipsoid (a "lobe"). Real
// Obsidian memories cluster into their lobe; ambient noise fills the rest.
export const BRAIN_CATEGORIES = [
  // The brain particles are one of the few sanctioned color spots — they
  // carry meaning (which category each memory belongs to). Warm + muted,
  // visibly distinct against the cinematic webcam. Chrome stays neutral.
  // Every category is CHROMATIC (muted, not neon) — the two biggest buckets
  // used to be near-grey, which made the whole vault read as a white cloud.
  { key: 'goals',    center: [ 0.0,  0.55,  0.45] as const, color: '#ffb070' },
  { key: 'projects', center: [ 0.65, 0.18,  0.40] as const, color: '#ff8a50' },
  { key: 'people',   center: [-0.65, 0.18,  0.40] as const, color: '#e89ab0' },
  { key: 'coding',   center: [ 0.55, 0.05, -0.35] as const, color: '#7fd8a0' },
  { key: 'ideas',    center: [ 0.0,  0.55, -0.40] as const, color: '#b8a4f0' },
  { key: 'sessions', center: [ 0.0, -0.55, -0.40] as const, color: '#6fb8e8' },
  { key: 'journal',  center: [ 0.0, -0.62,  0.10] as const, color: '#e8c878' },
  { key: 'fitness',  center: [-0.55, 0.00, -0.35] as const, color: '#d8e878' },
  { key: 'notes',    center: [ 0.0,  0.00,  0.05] as const, color: '#8fa0c8' },
] as const
export type CategoryKey = typeof BRAIN_CATEGORIES[number]['key']
const CAT_INDEX: Record<string, number> = Object.fromEntries(
  BRAIN_CATEGORIES.map((c, i) => [c.key, i]))

function categorizeMemory(label: string, tags: string[] = [], type = ''): CategoryKey {
  const s = (label + ' ' + tags.join(' ') + ' ' + type).toLowerCase()
  if (/\bgoal/.test(s)) return 'goals'
  if (/project|build|website|moodywalls|trading|nexus|corvus|blossom|launch/.test(s)) return 'projects'
  if (/friend|people|person|family|mom|dad|brother|sister/.test(s)) return 'people'
  if (/code|coding|programming|script|api|function|repo|github/.test(s)) return 'coding'
  if (/idea|concept|thought|brainstorm|theory/.test(s)) return 'ideas'
  if (type === 'session' || /session|log|daily|\bdiary\b/.test(s)) return 'sessions'
  if (/journal|reflection|review|gratitude/.test(s)) return 'journal'
  if (/fitness|workout|gym|\brun\b|exercise|train(ing)?\b/.test(s)) return 'fitness'
  return 'notes'
}

// Brain layout: cluster particles around their category lobe. Returns
// positions + per-particle category index (-1 = ambient noise).
function buildBrainLayout(memories: Memory[]): {
  positions: Float32Array; categories: Int8Array; orderedMemories: Memory[]
} {
  // Group memories by category in BRAIN_CATEGORIES order.
  const buckets: Memory[][] = BRAIN_CATEGORIES.map(() => [])
  for (const m of memories) {
    buckets[CAT_INDEX[categorizeMemory(m.label, m.tags as string[], m.type)]].push(m)
  }
  // Flat ordered memory list (matches particle order).
  const ordered: Memory[] = []
  for (const b of buckets) ordered.push(...b)

  // Fill the brain to a constant visual density: real memories first, then
  // ambient dust. A 1000-note vault reads as ~3000 living points.
  const AMBIENT = Math.max(600, 3000 - ordered.length)
  const N = ordered.length + AMBIENT
  const positions = new Float32Array(N * 3)
  const categories = new Int8Array(N)
  let s = 7717
  const rnd = () => { s = (s * 9301 + 49297) % 233280; return s / 233280 }
  const insideBrain = (x: number, y: number, z: number) =>
    ((x*x) + (y*y / 0.6) + (z*z / 0.72)) <= 1

  let p = 0
  // Cluster each category around its lobe centre. Cluster RADIUS scales with
  // bucket size — a 400-note category must occupy real volume, otherwise
  // hundreds of additive particles stack into a blown-out white core.
  buckets.forEach((bucket, catIdx) => {
    const [cx, cy, cz] = BRAIN_CATEGORIES[catIdx].center
    const B = bucket.length
    const R = Math.min(0.95, 0.34 + 0.5 * Math.sqrt(B / 300))
    for (let i = 0; i < B; i++) {
      // Important notes (sorted by weight) sit deeper; later ones fill the
      // lobe's shell outward.
      const fr = B > 1 ? i / (B - 1) : 0
      const spread = R * (0.30 + 0.70 * Math.pow(fr, 0.6))
      let x = 0, y = 0, z = 0
      for (let t = 0; t < 18; t++) {
        x = cx + (rnd() - 0.5) * spread * 1.7
        y = cy + (rnd() - 0.5) * spread * 1.35
        z = cz + (rnd() - 0.5) * spread * 1.5
        if (insideBrain(x, y, z)) break
      }
      positions[p*3] = x; positions[p*3+1] = y; positions[p*3+2] = z
      categories[p] = catIdx
      p++
    }
  })
  // Ambient noise particles — uniformly distributed inside the brain.
  while (p < N) {
    const x = (rnd() - 0.5) * 2
    const y = (rnd() - 0.5) * 1.55
    const z = (rnd() - 0.5) * 1.7
    if (!insideBrain(x, y, z)) continue
    const shell = 0.42 + 0.58 * Math.pow((x*x)+(y*y/0.6)+(z*z/0.72), 0.55)
    positions[p*3] = x * shell
    positions[p*3+1] = y * shell
    positions[p*3+2] = z * shell
    categories[p] = -1
    p++
  }
  return { positions, categories, orderedMemories: ordered }
}

// Boot layout: empty memories → pure ambient cloud. Replaced when /api/
// memories returns.
let BRAIN_POS_CACHE: Float32Array
let BRAIN_CAT_CACHE: Int8Array
{
  const init = buildBrainLayout([])
  BRAIN_POS_CACHE = init.positions
  BRAIN_CAT_CACHE = init.categories
}

// Voice spotlight: when set, particles outside this category fade out
// (UI is the lobe you're inspecting).
const spotlight: { cat: CategoryKey | null } = { cat: null }
export function setBrainSpotlight(c: CategoryKey | null) {
  spotlight.cat = c
  notifyMemories()         // tell brains to re-render with new uniform
}
export function getBrainSpotlight(): CategoryKey | null { return spotlight.cat }

// Real memories from the user's Obsidian vault. Loaded once on app start
// and mapped onto the FIRST N brain particles → those particles render
// brighter + warm so you can see at a glance which dots have content.
export interface Memory { id: string; label: string; type: string; weight: number; tags?: string[] }
let MEMORIES: Memory[] | null = null
let BRAIN_HAS_MEM_CACHE: Float32Array | null = null
// SEMANTIC edges (embedding-similarity pairs) + memory-id → particle index.
let SEM_EDGES: { a: string; b: string; s: number }[] = []
let MEM_INDEX: Map<string, number> = new Map()
let DATA_REV = 0                     // bumps when brain data changes
const memoryListeners = new Set<() => void>()
function notifyMemories() { DATA_REV++; memoryListeners.forEach(l => l()) }

// Fire once at module load — the FULL vault plus real semantic edges.
fetch('/api/brain/graph?limit=4000').then(r => r.json()).then(j => {
  const raw = (j.nodes || []) as Memory[]
  SEM_EDGES = (j.edges || []) as { a: string; b: string; s: number }[]
  // Lay out the brain semantically — memories cluster into their category
  // lobe, ambient noise fills the rest.
  const layout = buildBrainLayout(raw)
  BRAIN_POS_CACHE = layout.positions
  BRAIN_CAT_CACHE = layout.categories
  MEMORIES = layout.orderedMemories
  MEM_INDEX = new Map(MEMORIES.map((m, i) => [m.id, i]))
  const N = layout.positions.length / 3
  const arr = new Float32Array(N)
  for (let i = 0; i < MEMORIES.length; i++) arr[i] = 1
  BRAIN_HAS_MEM_CACHE = arr
  notifyMemories()
  // Pre-build the real-data geometry now (idle time) so the user's first
  // brain spawn is a pure cache hit — zero build work on the hot path.
  buildBrainGeometry()
}).catch(() => { MEMORIES = []; BRAIN_HAS_MEM_CACHE = new Float32Array(BRAIN_POS_CACHE.length / 3) })
export function getMemories(): Memory[] { return MEMORIES || [] }

// Where the grab handle sits, in LOCAL space of every spawned object.
// Below + slightly forward, like a JARVIS pedestal point.
const HANDLE_OFFSET = new THREE.Vector3(0, -1.05, 0)

// Distance from object centre to handle, in WORLD units, clamped so the
// handle stays reachable no matter how huge the object has been stretched.
function handleWorldPos(o: SObj): THREE.Vector3 {
  const offsetDist = Math.min(1.05 * o.scale, 1.5)
  return new THREE.Vector3(0, -offsetDist, 0).applyQuaternion(o.quat).add(o.pos)
}

// Map a NORMALISED screen position (e.g. hand x,y in [-1..1] or a clicked
// pixel) into the field-world coords used by DarkOrb.
function screenToWorld(nx: number, ny: number, depth = 0.4): THREE.Vector3 {
  return new THREE.Vector3(nx * 8.5, ny * 4.8, -1.4 + depth * 2.6)
}

function makeObj(type: SpatialType, pos: THREE.Vector3): SObj {
  return {
    id: uid++, type,
    pos: pos.clone(), vel: new THREE.Vector3(),
    quat: new THREE.Quaternion(),
    spin: new THREE.Vector3(0, 0, 0),   // NOTHING moves on its own — only when grabbed
    scale: 0.001, born: performance.now(),
    dying: false,
    grab: 'free', off: new THREE.Vector3(),
    baseSpan: 0, baseScale: 1, baseAngle: 0,
    baseQuat: new THREE.Quaternion(),
    brainLocal: type === 'brain' ? BRAIN_POS_CACHE : undefined,
  }
}

// Spawn — called from voice intent or a dev key.
export function spawnSpatial(type: SpatialType): number {
  const h = getHand()
  const present = h.present > 0.4
  const offset = objects.length * 2.4      // real clearance — objects are ~2 units wide
  const pos = present
    ? screenToWorld(h.ix, h.iy, h.depth)
    : new THREE.Vector3(-2.6 + offset, 0.2, 1.2)
  const o = makeObj(type, pos)
  objects.push(o)
  mode.kind = 'free'           // a fresh object NEVER inherits a leftover mode
  listeners.forEach(l => l())
  return o.id
}

// Spawn a SIMULATION (Simulation Mode). Same physics/grab as any object.
export function spawnSim(kind: SimKind, label?: string): number {
  const h = getHand()
  const present = h.present > 0.4
  const offset = objects.length * 2.4
  const pos = present
    ? screenToWorld(h.ix, h.iy, h.depth)
    : new THREE.Vector3(-1.6 + offset, 0.3, 1.0)
  const o = makeObj('sim', pos)
  o.simKind = kind
  o.simLabel = label || SIM_LABELS[kind]
  o.spin.set(0, 0, 0)                       // sims shouldn't idle-spin
  objects.push(o)
  mode.kind = 'free'           // fresh object never inherits a leftover mode
  listeners.forEach(l => l())
  return o.id
}

const SIM_LABELS: Record<SimKind, string> = {
  wave: 'WAVE', projectile: 'PROJECTILE MOTION', orbit: 'ORBIT', graph: 'FUNCTION',
  vectors: 'VECTOR FIELD', dna: 'DNA HELIX', market: 'MARKET GROWTH',
}

// OPEN a memory: aim the pinch-reticle (the circle between your fingers) at a
// brain dot and say "open" → the nearest dot blooms open into a readable card
// with that memory's real content. Returns true if a dot was opened.
export function openMemoryAtHand(): boolean {
  const h = getHand()
  if (h.present < 0.4) return false
  // The reticle sits at the thumb↔index midpoint — same point shown on screen.
  const rx = (h.ix + h.tx) / 2, ry = (h.iy + h.ty) / 2
  const at = screenToWorld(rx, ry, h.depth)
  let bestPt: THREE.Vector3 | null = null
  let bestK = -1, bestD = 9999
  let bestObj: SObj | null = null
  for (const o of objects) {
    if (o.type !== 'brain' || !o.brainLocal) continue
    // Only memory-BEARING particles are pluckable (the first MEMORIES.length
    // in particle order) — ambient dust carries no note, and skipping it
    // makes the scan ~3× cheaper.
    const N = Math.min(o.brainLocal.length / 3, MEMORIES?.length ?? 0)
    for (let k = 0; k < N; k++) {
      const wx = o.brainLocal[k * 3] * o.scale + o.pos.x
      const wy = o.brainLocal[k * 3 + 1] * o.scale + o.pos.y
      const wz = o.brainLocal[k * 3 + 2] * o.scale + o.pos.z
      const dx = wx - at.x, dy = wy - at.y, dz = wz - at.z
      const d = dx * dx + dy * dy + dz * dz
      if (d < bestD) { bestD = d; bestK = k; bestObj = o }
    }
  }
  if (bestObj && bestK >= 0 && bestD <= 9) {
    bestPt = new THREE.Vector3(
      bestObj.brainLocal![bestK * 3] * bestObj.scale + bestObj.pos.x,
      bestObj.brainLocal![bestK * 3 + 1] * bestObj.scale + bestObj.pos.y,
      bestObj.brainLocal![bestK * 3 + 2] * bestObj.scale + bestObj.pos.z,
    )
  }
  if (!bestPt) return false                     // reticle wasn't over a dot
  bloomMemoryCard(bestK, bestPt)
  return true
}

// Bloom a memory node open into its readable card — shared by voice-aim
// ("open"), hand pluck, and mouse click. Fetches the REAL note body.
export function bloomMemoryCard(idx: number, at: THREE.Vector3): void {
  const m2 = makeObj('memory', at)
  m2.grab = 'free'                                // opens in place, floating
  const mem = MEMORIES && idx >= 0 && idx < MEMORIES.length ? MEMORIES[idx] : null
  if (mem) { m2.label = mem.label; m2.memId = mem.id }
  objects.push(m2)
  listeners.forEach(l => l())
  if (mem && mem.id) {
    m2.memLoading = true
    fetch(`/api/memory?id=${encodeURIComponent(mem.id)}`).then(r => r.json()).then(j => {
      m2.memLoading = false
      if (j && j.ok) {
        m2.label = j.title || m2.label; m2.memText = (j.text || '').trim(); m2.memDay = j.day || ''
        m2.memTags = j.tags || []; m2.memConns = j.connections || []; m2.memConnCount = j.connection_count || 0
      }
      listeners.forEach(l => l())
    }).catch(() => { m2.memLoading = false })
  }
}

// ── Ambient wallpaper support ────────────────────────────────────────────────
// When CORVUS has been idle long enough to become a living wallpaper, the
// brain summons itself center-stage and rotates almost imperceptibly — the
// knowledge universe as the resting state of the desktop.
export function summonAmbientBrain(): void {
  let b: SObj | undefined = undefined
  for (let i = objects.length - 1; i >= 0; i--) {
    if (objects[i].type === 'brain' && !objects[i].dying) { b = objects[i]; break }
  }
  if (!b) {
    b = makeObj('brain', new THREE.Vector3(0, 0.15, 0.6))
    objects.push(b)
    mode.kind = 'free'
    listeners.forEach(l => l())
  }
  b.spin.set(0, 0.045, 0)          // one revolution ≈ 2.3 minutes — glacial, alive
}

export function stillAmbientBrain(): void {
  for (const o of objects) if (o.type === 'brain') o.spin.set(0, 0, 0)
}

export function dismissLastSpatial() {
  for (let i = objects.length - 1; i >= 0; i--) {
    if (!objects[i].dying) { objects[i].dying = true; listeners.forEach(l => l()); return }
  }
}

// Dismiss the most-recent spatial object of a specific type — used by voice
// ("close the brain", "get rid of the globe").
export function dismissSpatialByType(type: SpatialType): boolean {
  for (let i = objects.length - 1; i >= 0; i--) {
    if (!objects[i].dying && objects[i].type === type) {
      objects[i].dying = true; listeners.forEach(l => l()); return true
    }
  }
  return false
}

// Wipe everything in the room.
export function dismissAllSpatial() {
  let any = false
  for (const o of objects) if (!o.dying) { o.dying = true; any = true }
  if (any) listeners.forEach(l => l())
}

// ─── Holographic shader fragments (shared) ─────────────────────────────────
const HOLO_VERT = /* glsl */`
  varying vec3 vN; varying vec3 vV; varying vec3 vP;
  void main(){
    vec4 mv = modelViewMatrix * vec4(position,1.0);
    vN = normalize(normalMatrix * normal);
    vV = normalize(-mv.xyz);
    vP = position;
    gl_Position = projectionMatrix * mv;
  }
`
const HOLO_FRAG = /* glsl */`
  precision highp float;
  varying vec3 vN; varying vec3 vV; varying vec3 vP;
  uniform float uTime;
  uniform vec3  uTint;
  uniform float uFill;
  void main(){
    float fres = pow(1.0 - max(dot(normalize(vN), normalize(vV)), 0.0), 2.6);
    // scanlines for the JARVIS feel — value-only, restrained
    float scan = 0.85 + 0.15 * sin((vP.y * 60.0) + uTime * 2.2);
    vec3 col = uTint * (uFill + fres * 1.5) * scan;
    float a  = (uFill + fres * 0.85);
    gl_FragColor = vec4(col, a);
  }
`

function holoMaterial(tint = '#7fd4ff', fill = 0.10) {
  return new THREE.ShaderMaterial({
    vertexShader: HOLO_VERT, fragmentShader: HOLO_FRAG,
    uniforms: {
      uTime: { value: 0 },
      uTint: { value: new THREE.Color(tint) },
      uFill: { value: fill },
    },
    transparent: true, depthWrite: false,
    side: THREE.DoubleSide, blending: THREE.AdditiveBlending,
  })
}

// ─── Brain (the headline object) ────────────────────────────────────────────
// Procedural brain-shape point cloud + nearest-neighbour edges that pulse.

// Built geometry cached at MODULE level keyed by data revision — spawning a
// second brain (or respawning after dismiss) reuses it instantly.
let BRAIN_GEO_CACHE: { rev: number; pts: THREE.BufferGeometry; edges: THREE.BufferGeometry; semantic: boolean } | null = null

function buildBrainGeometry() {
  if (BRAIN_GEO_CACHE && BRAIN_GEO_CACHE.rev === DATA_REV) return BRAIN_GEO_CACHE
  // Positions come from the shared cache so pluck-search and render agree.
  const pos = BRAIN_POS_CACHE
  const N = pos.length / 3
  // Colour comes from the per-particle CATEGORY (real semantic clustering).
  // Ambient particles get a dim cool tint.
  let s = 91021
  const rnd = () => { s = (s * 9301 + 49297) % 233280; return s / 233280 }
  const colA = new Float32Array(N * 3)
  const sizeA = new Float32Array(N)
  const catA = new Float32Array(N)
  const ambient = new THREE.Color('#8a8a90')   // neutral warm-grey, readable on the dim webcam
  const catColors = BRAIN_CATEGORIES.map(c => new THREE.Color(c.color))
  for (let i = 0; i < N; i++) {
    const ci = BRAIN_CAT_CACHE[i]
    const col = ci >= 0 ? catColors[ci] : ambient
    colA[i*3] = col.r; colA[i*3+1] = col.g; colA[i*3+2] = col.b
    sizeA[i] = 0.55 + rnd() * 0.9
    catA[i] = ci
  }
  // ── Depth-aware density normalization ────────────────────────────────────
  // Count neighbours per particle with a spatial hash grid, then divide each
  // particle's alpha by its local density in the shader. Integrated
  // brightness becomes uniform across dense cores and sparse shells —
  // physically-motivated tone control instead of hand-tuned constants.
  const densA = new Float32Array(N)
  {
    const CELL = 0.20
    const grid = new Map<number, number>()
    const keyOf = (x: number, y: number, z: number) =>
      ((Math.floor(x / CELL) + 64) << 14) | ((Math.floor(y / CELL) + 64) << 7) | (Math.floor(z / CELL) + 64)
    for (let i = 0; i < N; i++) {
      const k = keyOf(pos[i*3], pos[i*3+1], pos[i*3+2])
      grid.set(k, (grid.get(k) || 0) + 1)
    }
    for (let i = 0; i < N; i++) {
      let count = 0
      const bx = Math.floor(pos[i*3] / CELL), by = Math.floor(pos[i*3+1] / CELL), bz = Math.floor(pos[i*3+2] / CELL)
      for (let dx = -1; dx <= 1; dx++)
        for (let dy = -1; dy <= 1; dy++)
          for (let dz = -1; dz <= 1; dz++) {
            const k = ((bx + dx + 64) << 14) | ((by + dy + 64) << 7) | (bz + dz + 64)
            count += grid.get(k) || 0
          }
      densA[i] = count
    }
  }

  const g = new THREE.BufferGeometry()
  g.setAttribute('position', new THREE.BufferAttribute(pos, 3))
  g.setAttribute('aCol', new THREE.BufferAttribute(colA, 3))
  g.setAttribute('aSize', new THREE.BufferAttribute(sizeA, 1))
  g.setAttribute('aDens', new THREE.BufferAttribute(densA, 1))
  // Per-particle "has a real memory attached" flag — drives the brighter
  // warm rendering for plucking targets.
  const memA = BRAIN_HAS_MEM_CACHE
    ? new Float32Array(BRAIN_HAS_MEM_CACHE)
    : new Float32Array(N)
  g.setAttribute('aHasMem', new THREE.BufferAttribute(memA, 1))
  g.setAttribute('aCat', new THREE.BufferAttribute(catA, 1))

  // ── Edges ────────────────────────────────────────────────────────────────
  // SEMANTIC when available: every line is a REAL meaning-link between two of
  // the user's notes (embedding similarity), colored by its endpoints'
  // categories with a slow signal-pulse. Fallback: sparse random neighbours.
  const ePos: number[] = []
  const eCol: number[] = []
  const ePhase: number[] = []
  const eStr: number[] = []
  const eCat: number[] = []
  let semantic = false
  if (SEM_EDGES.length && MEM_INDEX.size) {
    semantic = true
    for (const e of SEM_EDGES) {
      const i = MEM_INDEX.get(e.a); const j = MEM_INDEX.get(e.b)
      if (i === undefined || j === undefined) continue
      const phase = rnd()
      for (const k of [i, j]) {
        ePos.push(pos[k*3], pos[k*3+1], pos[k*3+2])
        const ci = BRAIN_CAT_CACHE[k]
        const c = ci >= 0 ? catColors[ci] : ambient
        eCol.push(c.r, c.g, c.b)
        ePhase.push(phase)
        eStr.push(e.s)
        eCat.push(ci)
      }
    }
  } else {
    for (let i = 0; i < N; i++) {
      let bestJ = -1, bestD = 999
      for (let k = 0; k < 6; k++) {
        const j = Math.floor(rnd() * N)
        if (j === i) continue
        const dx = pos[i*3]-pos[j*3], dy = pos[i*3+1]-pos[j*3+1], dz = pos[i*3+2]-pos[j*3+2]
        const d = Math.sqrt(dx*dx + dy*dy + dz*dz)
        if (d < bestD) { bestD = d; bestJ = j }
      }
      if (bestJ < 0 || bestD > 0.5) continue
      if (rnd() < 0.55) continue
      const phase = rnd()
      for (const k of [i, bestJ]) {
        ePos.push(pos[k*3], pos[k*3+1], pos[k*3+2])
        eCol.push(0.65, 0.66, 0.68)
        ePhase.push(phase)
        eStr.push(0.6)
        eCat.push(BRAIN_CAT_CACHE[k])
      }
    }
  }
  const eg = new THREE.BufferGeometry()
  eg.setAttribute('position', new THREE.BufferAttribute(new Float32Array(ePos), 3))
  eg.setAttribute('aCol', new THREE.BufferAttribute(new Float32Array(eCol), 3))
  eg.setAttribute('aPhase', new THREE.BufferAttribute(new Float32Array(ePhase), 1))
  eg.setAttribute('aStr', new THREE.BufferAttribute(new Float32Array(eStr), 1))
  eg.setAttribute('aCat', new THREE.BufferAttribute(new Float32Array(eCat), 1))
  BRAIN_GEO_CACHE = { rev: DATA_REV, pts: g, edges: eg, semantic }
  return BRAIN_GEO_CACHE
}

// Edge shader — colored synapses that carry a slow travelling pulse. Stronger
// semantic links glow brighter; the whole web breathes rather than strobes.
const EDGE_VERT = /* glsl */`
  attribute vec3 aCol; attribute float aPhase; attribute float aStr; attribute float aCat;
  varying vec3 vCol; varying float vPhase; varying float vStr; varying float vCat;
  void main(){
    vCol = aCol; vPhase = aPhase; vStr = aStr; vCat = aCat;
    gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0);
  }
`
const EDGE_FRAG = /* glsl */`
  precision highp float;
  varying vec3 vCol; varying float vPhase; varying float vStr; varying float vCat;
  uniform float uTime;
  uniform float uSpot;     // -1 = no spotlight, else category index to isolate
  void main(){
    float pulse = 0.5 + 0.5 * sin(uTime * 1.3 + vPhase * 6.28318);
    float strength = smoothstep(0.55, 0.95, vStr);
    float a = (0.05 + 0.16 * pulse) * (0.45 + strength * 0.9);
    // Spotlight: edges follow the points — non-matching categories recede.
    float spotMatch = step(0.5, 1.0 - abs(vCat - uSpot));
    float spotDim = (uSpot < -0.5) ? 1.0 : mix(0.08, 1.1, spotMatch);
    gl_FragColor = vec4(vCol * (0.55 + pulse * 0.65), a * spotDim);
  }
`

const BRAIN_VERT = /* glsl */`
  attribute vec3 aCol; attribute float aSize; attribute float aHasMem;
  attribute float aCat; attribute float aDens;
  varying vec3 vCol; varying float vTw; varying float vMem; varying float vCat;
  varying float vDens;
  uniform float uTime;
  void main(){
    vMem = aHasMem;
    vCat = aCat;
    vDens = aDens;
    vCol = aCol;   // category-tinted on the CPU side
    vTw = 0.5 + 0.5 * sin(uTime * (1.6 + aHasMem * 1.4) + aSize * 8.0);
    vec4 mv = modelViewMatrix * vec4(position,1.0);
    // Memories must be UNMISTAKABLE against the ambient dust — noticeably
    // larger; the frag shader also recedes non-memory dots.
    float sz = aSize * (2.2 + aHasMem * 4.6);
    gl_PointSize = clamp(sz * (260.0 / max(-mv.z, 0.1)), 1.2, 12.0);
    gl_Position = projectionMatrix * mv;
  }
`
const BRAIN_FRAG = /* glsl */`
  precision highp float;
  varying vec3 vCol; varying float vTw; varying float vMem; varying float vCat;
  varying float vDens;
  uniform float uSpot;     // -1 = no spotlight, else category index to isolate
  void main(){
    vec2 c = gl_PointCoord - 0.5;
    float d = length(c) * 2.0;            // 0 at centre … 1 at edge
    // Soft gaussian glow — premium, no hard rings. Bright tight core for
    // memory-bearing nodes, gentle falloff for ambient ones.
    float glow = exp(-d * d * (3.4 - vMem * 0.6));
    float core = exp(-d * d * 16.0) * (0.6 + vMem * 0.8);   // hot centre
    // Density normalization: divide by local neighbour count so integrated
    // brightness stays uniform — dense cores keep their HUE instead of
    // blowing out white, sparse shells stay luminous.
    float densNorm = 1.0 / (0.55 + vDens * 0.055);
    float s = (glow * (0.30 + vMem * 0.26) + core * 0.62) * densNorm;
    // Ambient dust recedes hard — every bright dot IS a real, openable memory.
    s *= mix(0.38, 1.0, vMem);
    if (s <= 0.004) discard;
    float lift = (0.62 + vTw * 0.30) * (1.0 + vMem * 0.4);
    // memories pull slightly toward warm white at the core for richness
    vec3 col = mix(vCol, vec3(1.0, 0.96, 0.88), core * vMem * 0.25);
    float spotMatch = step(-0.5, uSpot) * step(0.5, 1.0 - abs(vCat - uSpot));
    float spotDim = (uSpot < -0.5) ? 1.0 : mix(0.12, 1.2, spotMatch);
    gl_FragColor = vec4(col, s * lift * spotDim);
  }
`

const _SPOT_FWD = new THREE.Vector3(0, 0, 1)

function Brain({ o }: { o: SObj }) {
  const groupRef = useRef<THREE.Group>(null)
  // Re-build the geometry once real memories load so the per-particle
  // memory-bearing flag goes from "all empty" → real distribution.
  const [memRev, setMemRev] = useState(0)
  useEffect(() => {
    const l = () => setMemRev(v => v + 1)
    memoryListeners.add(l); return () => { memoryListeners.delete(l) }
  }, [])
  const { pts, edges } = useMemo(buildBrainGeometry, [memRev])
  const pmat = useMemo(() => new THREE.ShaderMaterial({
    vertexShader: BRAIN_VERT, fragmentShader: BRAIN_FRAG,
    uniforms: { uTime: { value: 0 }, uSpot: { value: -1 } },
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
  }), [])
  const emat = useMemo(() => new THREE.ShaderMaterial({
    vertexShader: EDGE_VERT, fragmentShader: EDGE_FRAG,
    uniforms: { uTime: { value: 0 }, uSpot: { value: -1 } },
    transparent: true, depthWrite: false, blending: THREE.AdditiveBlending,
  }), [])

  // ── Hover label: point at a node with the mouse → its real title appears ──
  const [hoverIdx, setHoverIdx] = useState(-1)
  const { raycaster } = useThree()
  const hoverMem = hoverIdx >= 0 && MEMORIES && hoverIdx < MEMORIES.length ? MEMORIES[hoverIdx] : null
  const hoverPos: [number, number, number] | null = hoverMem
    ? [BRAIN_POS_CACHE[hoverIdx*3], BRAIN_POS_CACHE[hoverIdx*3+1], BRAIN_POS_CACHE[hoverIdx*3+2]]
    : null
  const hoverCat = hoverMem
    ? BRAIN_CATEGORIES[Math.max(0, BRAIN_CAT_CACHE[hoverIdx])] : null

  useFrame(({ clock }, dt) => {
    pmat.uniforms.uTime.value = clock.elapsedTime
    emat.uniforms.uTime.value = clock.elapsedTime
    const spot = getBrainSpotlight()
    const spotIdx = spot ? CAT_INDEX[spot] : -1
    pmat.uniforms.uSpot.value = spotIdx
    emat.uniforms.uSpot.value = spotIdx
    // picking threshold tracks world size so hover works at any stretch
    raycaster.params.Points.threshold = 0.045 * Math.max(0.5, o.scale)

    // ── Zoom-to-cluster: "show goals" rotates that lobe to face you and
    // breathes the brain up; clearing the spotlight returns it. Never
    // fights the user: only while free and not mid-gesture.
    if (spot && o.grab === 'free' && getSpatialMode() === 'free' && !o.dying) {
      if (o.spotBase === undefined) o.spotBase = o.scale
      const c = BRAIN_CATEGORIES[spotIdx].center
      const dir = new THREE.Vector3(c[0], c[1], c[2]).normalize()
      const target = new THREE.Quaternion().setFromUnitVectors(dir, _SPOT_FWD)
      o.quat.slerp(target, Math.min(1, dt * 2.6))
      const want = Math.min(o.spotBase * 1.45, 20)
      o.scale += (want - o.scale) * Math.min(1, dt * 2.6)
    } else if (spot && (o.grab !== 'free' || getSpatialMode() !== 'free')) {
      // User took over (grab/stretch/rotate) mid-spotlight — their size is
      // now the truth; never snap back to the pre-spotlight scale.
      o.spotBase = undefined
    } else if (!spot && o.spotBase !== undefined) {
      o.scale += (o.spotBase - o.scale) * Math.min(1, dt * 2.6)
      if (Math.abs(o.scale - o.spotBase) < 0.02) { o.scale = o.spotBase; o.spotBase = undefined }
    }
  })
  return (
    <group ref={groupRef}>
      <lineSegments geometry={edges} material={emat} />
      <points
        geometry={pts} material={pmat}
        onPointerMove={(e) => {
          const idx = e.index ?? -1
          setHoverIdx(idx >= 0 && MEMORIES && idx < MEMORIES.length ? idx : -1)
        }}
        onPointerOut={() => setHoverIdx(-1)}
        onClick={(e) => {
          const idx = e.index ?? -1
          if (idx < 0 || !MEMORIES || idx >= MEMORIES.length) return
          e.stopPropagation()
          // local node position → world space (respect grab/stretch/rotate)
          const world = new THREE.Vector3(
            BRAIN_POS_CACHE[idx*3], BRAIN_POS_CACHE[idx*3+1], BRAIN_POS_CACHE[idx*3+2],
          ).multiplyScalar(o.scale).applyQuaternion(o.quat).add(o.pos)
          bloomMemoryCard(idx, world)
          setHoverIdx(-1)
        }}
      />
      {hoverMem && hoverPos && hoverCat && (
        <Html position={hoverPos} center style={{ pointerEvents: 'none' }} zIndexRange={[40, 0]}>
          <div style={{
            transform: 'translateY(-18px)',
            fontFamily: "-apple-system, 'Inter', 'Segoe UI', system-ui, sans-serif",
            whiteSpace: 'nowrap', textAlign: 'center',
            animation: 'novaHoverIn .18s cubic-bezier(.22,1,.36,1) both',
          }}>
            <style>{`@keyframes novaHoverIn{0%{opacity:0;transform:translateY(-13px)}100%{opacity:1;transform:translateY(-18px)}}`}</style>
            <div style={{
              fontSize: 11.5, fontWeight: 560, color: 'rgba(245,245,247,0.96)',
              background: 'rgba(10,10,12,0.82)', padding: '4px 10px',
              border: `1px solid ${hoverCat.color}55`, borderRadius: 6,
              backdropFilter: 'blur(12px)', maxWidth: 260,
              overflow: 'hidden', textOverflow: 'ellipsis',
            }}>{hoverMem.label}</div>
            <div style={{
              marginTop: 3, fontFamily: "'Share Tech Mono', monospace",
              fontSize: 8, letterSpacing: 2, textTransform: 'uppercase',
              color: hoverCat.color, opacity: 0.85,
            }}>{hoverCat.key} · click to open</div>
          </div>
        </Html>
      )}
      <BaseRing />
    </group>
  )
}

// ─── Shared geometry cache ──────────────────────────────────────────────────
// Geometries are immutable — build each ONCE at module scope and share across
// every spawn. Rebuilding a 96×96 sphere + wireframe + edges per spawn was a
// visible hitch; now spawning any object allocates nothing heavy.
const GEO = (() => {
  let cache: Record<string, THREE.BufferGeometry> | null = null
  return () => {
    if (cache) return cache
    const box = new THREE.BoxGeometry(1.1, 1.1, 1.1)
    const sphere = new THREE.SphereGeometry(0.85, 48, 48)
    const torus = new THREE.TorusGeometry(0.85, 0.28, 24, 96)
    cache = {
      box,
      boxEdges: new THREE.EdgesGeometry(box),
      sphere,
      sphereWire: new THREE.WireframeGeometry(new THREE.SphereGeometry(0.85, 20, 20)),
      torus,
      torusWire: new THREE.WireframeGeometry(new THREE.TorusGeometry(0.85, 0.28, 12, 48)),
      globe: new THREE.SphereGeometry(1, 64, 64),
      globeWire: new THREE.WireframeGeometry(new THREE.IcosahedronGeometry(1.005, 3)),
      globeRim: new THREE.SphereGeometry(1.04, 48, 48),
      baseRing: new THREE.RingGeometry(1.05, 1.18, 96),
      affordRing: new THREE.RingGeometry(1.08, 1.12, 96),
      anchorDot: new THREE.SphereGeometry(0.10, 16, 16),
      handleDot: new THREE.SphereGeometry(0.045, 16, 16),
      handleRing: new THREE.RingGeometry(0.16, 0.185, 48),
      memDot: new THREE.SphereGeometry(0.055, 16, 16),
    }
    return cache
  }
})()

// ─── Globe ──────────────────────────────────────────────────────────────────
// Real Earth imagery, served LOCALLY (no CDN) and loaded WITHOUT Suspense —
// the old useLoader approach suspended the ENTIRE scene (every object blanked)
// while a 2048px texture came over the network. Now the globe spawns
// instantly as a hologram and the skin fades in when the texture is ready.
const EARTH_TEX_URL = '/textures/earth_atmos_2048.jpg'
let EARTH_TEX: THREE.Texture | null = null
const earthTexListeners = new Set<() => void>()
new THREE.TextureLoader().load(EARTH_TEX_URL, t => {
  t.colorSpace = THREE.SRGBColorSpace
  EARTH_TEX = t
  earthTexListeners.forEach(l => l())
}, undefined, () => { /* offline → hologram-only globe, still instant */ })

function Globe({ o: _o }: { o: SObj }) {
  const [, setRev] = useState(0)
  useEffect(() => {
    if (EARTH_TEX) return
    const l = () => setRev(v => v + 1)
    earthTexListeners.add(l); return () => { earthTexListeners.delete(l) }
  }, [])
  const g = GEO()
  const skinMat = useMemo(() => new THREE.MeshBasicMaterial({
    map: EARTH_TEX, transparent: true, opacity: 0,
  }), [EARTH_TEX ? 1 : 0])   // eslint-disable-line react-hooks/exhaustive-deps
  const wireMat = useMemo(() => new THREE.LineBasicMaterial({
    color: '#dfdfe2', transparent: true, opacity: 0.22,
    depthWrite: false, blending: THREE.AdditiveBlending,
  }), [])
  const rimMat = useMemo(() => holoMaterial('#d8dde2', 0.04), [])
  useFrame(({ clock }, dt) => {
    (rimMat.uniforms.uTime).value = clock.elapsedTime
    // fade the photographic skin in once the texture exists
    const want = EARTH_TEX ? 0.86 : 0
    skinMat.opacity += (want - skinMat.opacity) * Math.min(1, dt * 4)
  })
  return (
    <group>
      <mesh geometry={g.globe} material={skinMat} />
      <lineSegments geometry={g.globeWire} material={wireMat} />
      <mesh geometry={g.globeRim} material={rimMat} />
      <BaseRing />
    </group>
  )
}

// ─── Cube ───────────────────────────────────────────────────────────────────
// Shared inner-dust geometry — identical drift pattern across cubes is
// imperceptible and saves a rebuild per spawn.
let CUBE_DUST: THREE.BufferGeometry | null = null
function cubeDust() {
  if (CUBE_DUST) return CUBE_DUST
  const N = 70
  const pos = new Float32Array(N * 3)
  for (let i = 0; i < N; i++) {
    pos[i*3]   = (Math.random() - 0.5) * 0.95
    pos[i*3+1] = (Math.random() - 0.5) * 0.95
    pos[i*3+2] = (Math.random() - 0.5) * 0.95
  }
  CUBE_DUST = new THREE.BufferGeometry()
  CUBE_DUST.setAttribute('position', new THREE.BufferAttribute(pos, 3))
  return CUBE_DUST
}

function Cube({ o: _o }: { o: SObj }) {
  const g = GEO()
  const fillMat = useMemo(() => holoMaterial('#c8ccd0', 0.05), [])
  const edgeMat = useMemo(() => new THREE.LineBasicMaterial({
    color: '#f0f0f2', transparent: true, opacity: 0.75,
    depthWrite: false, blending: THREE.AdditiveBlending,
  }), [])
  const dustMat = useMemo(() => new THREE.PointsMaterial({
    size: 0.03, color: '#dfe2e5', transparent: true, opacity: 0.65,
    depthWrite: false, blending: THREE.AdditiveBlending,
  }), [])
  useFrame(({ clock }) => { (fillMat.uniforms.uTime).value = clock.elapsedTime })
  return (
    <group>
      <mesh geometry={g.box} material={fillMat} />
      <lineSegments geometry={g.boxEdges} material={edgeMat} />
      <points geometry={cubeDust()} material={dustMat} />
      <BaseRing />
    </group>
  )
}

// Generic primitives kept simple — sphere and torus, holo-style.
function Sphere({ o: _o }: { o: SObj }) {
  const g = GEO()
  const fillMat = useMemo(() => holoMaterial('#c8ccd0', 0.08), [])
  const wireMat = useMemo(() => new THREE.LineBasicMaterial({
    color: '#e8e8eb', transparent: true, opacity: 0.40,
    depthWrite: false, blending: THREE.AdditiveBlending }), [])
  useFrame(({ clock }) => { (fillMat.uniforms.uTime).value = clock.elapsedTime })
  return <group>
    <mesh geometry={g.sphere} material={fillMat} />
    <lineSegments geometry={g.sphereWire} material={wireMat} />
    <BaseRing />
  </group>
}
function Torus({ o: _o }: { o: SObj }) {
  const g = GEO()
  const fillMat = useMemo(() => holoMaterial('#ffb070', 0.10), [])
  const wireMat = useMemo(() => new THREE.LineBasicMaterial({
    color: '#ffd9a8', transparent: true, opacity: 0.55,
    depthWrite: false, blending: THREE.AdditiveBlending }), [])
  useFrame(({ clock }) => { (fillMat.uniforms.uTime).value = clock.elapsedTime })
  return <group>
    <mesh geometry={g.torus} material={fillMat} />
    <lineSegments geometry={g.torusWire} material={wireMat} />
    <BaseRing />
  </group>
}

// An OPENED memory — a small amber node that blooms open into a readable card
// showing the real note: the day, the title, and what you actually said/did.
// The card is a fixed-size, screen-anchored panel (no distanceFactor weirdness)
// that animates open from the dot.
function Memory({ o }: { o: SObj }) {
  const dotGeom = GEO().memDot
  const dotMat = useMemo(() => new THREE.MeshBasicMaterial({
    color: '#f0c480', transparent: true, opacity: 0.95,
    depthWrite: false, blending: THREE.AdditiveBlending,
  }), [])
  return (
    <group>
      {/* the source node — small, warm, not a big white blob */}
      <mesh geometry={dotGeom} material={dotMat} />
      <Html position={[0, 0, 0]} center style={{ pointerEvents: 'none' }}>
        <div className="nova-mem-card" style={{
          width: 360, marginBottom: 150,   // float the card above the dot
          fontFamily: "-apple-system, 'Inter', 'Segoe UI', system-ui, sans-serif",
          color: 'rgba(245,245,247,0.97)',
          background: 'rgba(12,12,14,0.9)',
          border: '1px solid rgba(232,200,144,0.20)',
          borderRadius: 10,
          backdropFilter: 'blur(18px)',
          boxShadow: '0 22px 70px rgba(0,0,0,0.6)',
          overflow: 'hidden',
          transformOrigin: 'bottom center',
          animation: 'novaMemOpen .5s cubic-bezier(.22,1,.36,1) both',
          pointerEvents: 'auto',           // the card is a real surface — closable, navigable
          position: 'relative',
        }}>
          <button
            onClick={() => { o.dying = true; o.dyingSince = performance.now() }}
            style={{
              position: 'absolute', top: 8, right: 10, zIndex: 2,
              background: 'transparent', border: 'none', cursor: 'pointer',
              color: 'rgba(200,200,206,0.55)', fontSize: 14, lineHeight: 1,
              padding: 4, fontFamily: 'inherit',
            }}
            onMouseEnter={e => { (e.target as HTMLElement).style.color = 'rgba(245,245,247,0.95)' }}
            onMouseLeave={e => { (e.target as HTMLElement).style.color = 'rgba(200,200,206,0.55)' }}
          >✕</button>
          <style>{`@keyframes novaMemOpen{0%{opacity:0;transform:scale(.62) translateY(16px);filter:blur(6px)}100%{opacity:1;transform:scale(1) translateY(0);filter:blur(0)}}`}</style>
          {o.memDay && (
            <div style={{
              fontFamily: "'Share Tech Mono', ui-monospace, monospace",
              fontSize: 9, letterSpacing: 2.4, textTransform: 'uppercase',
              color: 'rgba(232,200,144,0.85)', padding: '11px 16px 0',
            }}>{o.memDay}</div>
          )}
          <div style={{
            fontSize: 15, fontWeight: 560, letterSpacing: 0.1, lineHeight: 1.3,
            padding: o.memDay ? '5px 16px 0' : '13px 16px 0',
          }}>{o.label || 'memory'}</div>
          {o.memLoading ? (
            <div style={{ fontSize: 11, opacity: 0.5, padding: '8px 16px 14px' }}>recalling…</div>
          ) : o.memText ? (
            <div style={{
              fontSize: 12, lineHeight: 1.6, fontWeight: 400,
              color: 'rgba(228,228,232,0.88)', padding: '9px 16px 16px',
              maxHeight: 420, overflow: 'hidden', whiteSpace: 'pre-wrap',
              maskImage: 'linear-gradient(to bottom, #000 88%, transparent)',
              WebkitMaskImage: 'linear-gradient(to bottom, #000 88%, transparent)',
            }}>{o.memText.slice(0, 1400)}</div>
          ) : (
            <div style={{ fontSize: 11, opacity: 0.45, padding: '8px 16px 14px' }}>(no content)</div>
          )}
          {/* REAL connections — what this memory links to. Substance, not decor. */}
          {o.memConns && o.memConns.length > 0 && (
            <div style={{
              borderTop: '1px solid rgba(255,255,255,0.07)',
              padding: '10px 16px 13px',
            }}>
              <div style={{
                fontFamily: "'Share Tech Mono', ui-monospace, monospace",
                fontSize: 8.5, letterSpacing: 2.4, textTransform: 'uppercase',
                color: 'rgba(232,200,144,0.7)', marginBottom: 8,
              }}>RELATED MEMORIES{o.memConnCount ? ` · ${o.memConnCount}` : ''}</div>
              <div style={{ display: 'flex', flexDirection: 'column' }}>
                {o.memConns.slice(0, 5).map((c, ci) => (
                  <div key={c.id}
                    onClick={() => {
                      // Navigate the knowledge graph: bloom the related memory
                      // beside this card. Falls back gracefully if unindexed.
                      const idx = MEM_INDEX.get(c.id)
                      if (idx !== undefined) {
                        bloomMemoryCard(idx, o.pos.clone().add(new THREE.Vector3(1.1, 0.1, 0.05)))
                      }
                    }}
                    style={{
                      padding: '7px 0', cursor: 'pointer',
                      borderTop: ci > 0 ? '1px solid rgba(255,255,255,0.05)' : 'none',
                      transition: 'background .15s ease',
                    }}
                    onMouseEnter={e => { (e.currentTarget as HTMLElement).style.background = 'rgba(232,200,144,0.06)' }}
                    onMouseLeave={e => { (e.currentTarget as HTMLElement).style.background = 'transparent' }}
                  >
                    <div style={{ display: 'flex', justifyContent: 'space-between', gap: 10, alignItems: 'baseline' }}>
                      <span style={{
                        fontSize: 11.5, fontWeight: 500, color: 'rgba(240,236,226,0.95)',
                        overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap', flex: 1,
                      }}>{c.title}</span>
                      {typeof c.score === 'number' && (
                        <span style={{
                          fontFamily: "'Share Tech Mono', monospace",
                          fontSize: 9, color: 'rgba(232,200,144,0.8)', flexShrink: 0,
                        }}>{Math.round(c.score * 100)}%</span>
                      )}
                    </div>
                    {c.reason && (
                      <div style={{ fontSize: 10, color: 'rgba(200,200,206,0.55)', marginTop: 2, lineHeight: 1.4 }}>{c.reason}</div>
                    )}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </Html>
    </group>
  )
}

// Mode affordances — visible cues that appear on the FOCUSED object
// when a manipulation mode is active. Renders in WORLD space (sibling of
// the body) so the affordance distance stays consistent at any zoom.
function ModeAffordances({ o }: { o: SObj }) {
  const ringRef = useRef<THREE.Mesh>(null)
  const leftRef = useRef<THREE.Mesh>(null)
  const rightRef = useRef<THREE.Mesh>(null)
  const groupRef = useRef<THREE.Group>(null)
  const ringGeom = GEO().affordRing
  const anchorGeom = GEO().anchorDot
  const ringMat = useMemo(() => new THREE.MeshBasicMaterial({
    color: '#ffb070', transparent: true, opacity: 0,
    side: THREE.DoubleSide, depthWrite: false,
    blending: THREE.AdditiveBlending,
  }), [])
  const anchorMat = useMemo(() => new THREE.MeshBasicMaterial({
    color: '#f0f0f2', transparent: true, opacity: 0,
    depthWrite: false, blending: THREE.AdditiveBlending,
  }), [])
  useFrame(({ clock }) => {
    if (!groupRef.current) return
    // Centre on the object in WORLD space, no scale inheritance.
    groupRef.current.position.copy(o.pos)
    groupRef.current.quaternion.copy(o.quat)
    const focused = focusedObject() === o
    const m = mode.kind
    const t = clock.elapsedTime
    const pulse = 0.7 + Math.sin(t * 2.6) * 0.3
    // The visible affordance radius stays roughly constant even when the
    // brain is stretched 10×.
    const r = Math.min(1.4 + o.scale * 0.05, 2.5)
    if (ringRef.current) {
      // Rotate UI removed — "rotate" just rotates, no overlay ring.
      ringRef.current.scale.setScalar(r)
      ;(ringRef.current.material as THREE.MeshBasicMaterial).opacity = 0
    }
    if (leftRef.current && rightRef.current) {
      const showStretch = focused && m === 'stretch'
      const op = showStretch ? 0.85 * pulse : 0
      const s = 1 + (o.scale - 1) * 0.06   // grow slightly with object
      leftRef.current.position.set(-r, 0, 0)
      rightRef.current.position.set(r, 0, 0)
      leftRef.current.scale.setScalar(s)
      rightRef.current.scale.setScalar(s)
      ;(leftRef.current.material as THREE.MeshBasicMaterial).opacity = op
      ;(rightRef.current.material as THREE.MeshBasicMaterial).opacity = op
    }
  })
  return (
    <group ref={groupRef}>
      <mesh ref={ringRef} geometry={ringGeom} material={ringMat}
        rotation={[-Math.PI / 2, 0, 0]} />
      <mesh ref={leftRef} geometry={anchorGeom} material={anchorMat} />
      <mesh ref={rightRef} geometry={anchorGeom} material={anchorMat} />
    </group>
  )
}

const ZERO_V3 = new THREE.Vector3()

// Grab RETICLE — a small, camera-facing ring at the object's center that
// appears ONLY when your open hand is near (hover) or while you're holding it.
// Camera-facing = never reads as a "Saturn" planet. Amber when held, faint
// neutral on hover, invisible otherwise so the room stays clean.
function HoloHandle({ o }: { o: SObj }) {
  const groupRef = useRef<THREE.Group>(null)
  const ringRef = useRef<THREE.Mesh>(null)
  const dotGeom = GEO().handleDot
  const dotMat = useMemo(() => new THREE.MeshBasicMaterial({
    color: '#f0f0f2', transparent: true, opacity: 0,
    depthWrite: false, blending: THREE.AdditiveBlending,
  }), [])
  // thin ring, faces the camera each frame (billboard)
  const ringGeom = GEO().handleRing
  const ringMat = useMemo(() => new THREE.MeshBasicMaterial({
    color: '#e8e8eb', transparent: true, opacity: 0,
    side: THREE.DoubleSide, depthWrite: false, blending: THREE.AdditiveBlending,
  }), [])
  const dotRef = useRef<THREE.Mesh>(null)
  useFrame(({ clock, camera }) => {
    if (!groupRef.current) return
    groupRef.current.position.copy(o.pos)         // at the object's CENTER
    groupRef.current.quaternion.copy(camera.quaternion)  // billboard → reticle, not planet
    const t = clock.elapsedTime
    const held = o.grab !== 'free'
    const hv = o.hover ?? 0
    // ALWAYS faintly visible so the grab point is identifiable on every
    // object — brightens on hover, glows amber when held.
    const base = 0.32                              // baseline visibility
    const vis = held ? 1 : Math.max(base, hv)
    const pulse = 0.8 + Math.sin(t * (held ? 5 : 2.2)) * 0.2
    const s = Math.min(0.6 + o.scale * 0.5, 3.2)
    if (ringRef.current) {
      ringRef.current.scale.setScalar(s)
      const rm = ringRef.current.material as THREE.MeshBasicMaterial
      rm.opacity = vis * (held ? 0.9 : 0.55) * pulse
      rm.color.setStyle(held ? '#f0c480' : '#e8e8eb')
    }
    if (dotRef.current) {
      const dm = dotRef.current.material as THREE.MeshBasicMaterial
      dm.opacity = vis * (held ? 0.95 : 0.6) * pulse
      dm.color.setStyle(held ? '#f4d49a' : '#f0f0f2')
    }
  })
  return (
    <group ref={groupRef}>
      <mesh ref={ringRef} geometry={ringGeom} material={ringMat} />
      <mesh ref={dotRef} geometry={dotGeom} material={dotMat} />
    </group>
  )
}

// The JARVIS "pedestal" — a soft glowing ring under every spawned hologram.
function BaseRing() {
  const geom = GEO().baseRing
  const mat = useMemo(() => new THREE.MeshBasicMaterial({
    color: '#dfdfe2', transparent: true, opacity: 0.32,
    side: THREE.DoubleSide, depthWrite: false,
    blending: THREE.AdditiveBlending,
  }), [])
  return (
    <mesh geometry={geom} material={mat}
      position={[0, -1.05, 0]} rotation={[-Math.PI / 2, 0, 0]} />
  )
}

// ─── SIMULATION MODE ───────────────────────────────────────────────────────
// Abstract ideas become manipulatable spatial reality. Each sim is real
// animated geometry (not a flat diagram), grabbable/scalable like any object.
// Understanding > spectacle: restrained palette, legible motion.
const SIM_ACCENT = '#e8c890'        // warm amber — the one meaningful accent
const SIM_NEUTRAL = '#cfd2d5'

// One-line intuition for each sim — understanding > spectacle.
const SIM_CAPTION: Record<SimKind, string> = {
  wave: 'amplitude travels; the medium only moves up and down',
  projectile: 'gravity bends the path into a parabola',
  orbit: 'velocity sideways + gravity inward = a stable orbit',
  graph: 'y rises and falls smoothly as x sweeps across',
  vectors: 'each arrow is the force/flow at that point in space',
  dna: 'two strands twist; rungs are complementary base pairs',
  market: 'compounding turns steady growth into a steep curve',
}

function Sim({ o }: { o: SObj }) {
  const kind = o.simKind || 'wave'
  return (
    <group>
      {kind === 'wave' && <SimWave />}
      {kind === 'projectile' && <SimProjectile />}
      {kind === 'orbit' && <SimOrbit />}
      {kind === 'graph' && <SimGraph />}
      {kind === 'vectors' && <SimVectors />}
      {kind === 'dna' && <SimDNA />}
      {kind === 'market' && <SimMarket />}
      {o.simLabel && (
        <Html position={[0, -1.25, 0]} center style={{ pointerEvents: 'none' }}>
          <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 5 }}>
            <div style={{
              fontFamily: "'Share Tech Mono', ui-monospace, monospace",
              fontSize: 10, letterSpacing: 3, fontWeight: 400, padding: '3px 9px',
              color: 'rgba(232,200,144,0.85)',
              background: 'rgba(14,14,16,0.7)',
              border: '1px solid rgba(232,200,144,0.18)',
              borderRadius: 3, backdropFilter: 'blur(10px)', whiteSpace: 'nowrap',
            }}>{o.simLabel}</div>
            <div style={{
              fontFamily: "-apple-system, 'Inter', system-ui, sans-serif",
              fontSize: 11, fontWeight: 420, maxWidth: 240, textAlign: 'center',
              color: 'rgba(228,228,232,0.7)', lineHeight: 1.4,
              textShadow: '0 1px 10px rgba(0,0,0,0.6)',
            }}>{SIM_CAPTION[kind]}</div>
          </div>
        </Html>
      )}
    </group>
  )
}

// Animated travelling sine surface — "visualize a wave / a function in motion".
function SimWave() {
  const NX = 40, NZ = 16, SP = 0.09
  const geom = useMemo(() => {
    const g = new THREE.BufferGeometry()
    const pos = new Float32Array(NX * NZ * 3)
    g.setAttribute('position', new THREE.BufferAttribute(pos, 3))
    return g
  }, [])
  const mat = useMemo(() => new THREE.PointsMaterial({
    color: SIM_ACCENT, size: 0.045, transparent: true, opacity: 0.9,
    depthWrite: false, blending: THREE.AdditiveBlending,
  }), [])
  useFrame(({ clock }) => {
    const t = clock.elapsedTime
    const p = geom.attributes.position.array as Float32Array
    let i = 0
    for (let x = 0; x < NX; x++) for (let z = 0; z < NZ; z++) {
      const wx = (x - NX / 2) * SP, wz = (z - NZ / 2) * SP
      const wy = Math.sin(wx * 3.0 - t * 2.2) * 0.32 * Math.cos(wz * 1.4)
      p[i++] = wx; p[i++] = wy; p[i++] = wz
    }
    geom.attributes.position.needsUpdate = true
  })
  return <points geometry={geom} material={mat} />
}

// A ball arcing under gravity, looping — "show projectile motion / gravity".
function SimProjectile() {
  const ballGeom = useMemo(() => new THREE.SphereGeometry(0.08, 20, 20), [])
  const ballMat = useMemo(() => new THREE.MeshBasicMaterial({ color: SIM_ACCENT }), [])
  const ballRef = useRef<THREE.Mesh>(null)
  // ground line + dashed parabola trail
  const ground = useMemo(() => {
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.BufferAttribute(new Float32Array([-1, -0.5, 0, 1, -0.5, 0]), 3))
    return g
  }, [])
  const arc = useMemo(() => {
    const g = new THREE.BufferGeometry(); const pts: number[] = []
    const v0 = 2.2, ang = Math.PI / 3.4, g0 = 4.2
    for (let s = 0; s <= 40; s++) {
      const tt = (s / 40) * (2 * v0 * Math.sin(ang) / g0)
      pts.push(-1 + v0 * Math.cos(ang) * tt, -0.5 + v0 * Math.sin(ang) * tt - 0.5 * g0 * tt * tt, 0)
    }
    g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(pts), 3))
    return g
  }, [])
  useFrame(({ clock }) => {
    if (!ballRef.current) return
    const v0 = 2.2, ang = Math.PI / 3.4, g0 = 4.2
    const flight = 2 * v0 * Math.sin(ang) / g0
    const tt = (clock.elapsedTime % flight)
    ballRef.current.position.set(
      -1 + v0 * Math.cos(ang) * tt,
      -0.5 + v0 * Math.sin(ang) * tt - 0.5 * g0 * tt * tt, 0)
  })
  return (
    <group>
      <line>
        <bufferGeometry attach="geometry" {...ground} />
        <lineBasicMaterial attach="material" color={SIM_NEUTRAL} transparent opacity={0.4} />
      </line>
      <line>
        <bufferGeometry attach="geometry" {...arc} />
        <lineBasicMaterial attach="material" color={SIM_NEUTRAL} transparent opacity={0.3} />
      </line>
      <mesh ref={ballRef} geometry={ballGeom} material={ballMat} />
    </group>
  )
}

// A body orbiting a central mass — "show an orbit / gravity / planets".
function SimOrbit() {
  const sunGeom = useMemo(() => new THREE.SphereGeometry(0.16, 24, 24), [])
  const sunMat = useMemo(() => new THREE.MeshBasicMaterial({ color: SIM_ACCENT }), [])
  const planetGeom = useMemo(() => new THREE.SphereGeometry(0.07, 18, 18), [])
  const planetMat = useMemo(() => new THREE.MeshBasicMaterial({ color: SIM_NEUTRAL }), [])
  const ring = useMemo(() => new THREE.RingGeometry(0.78, 0.80, 64), [])
  const ringMat = useMemo(() => new THREE.MeshBasicMaterial({
    color: SIM_NEUTRAL, transparent: true, opacity: 0.22, side: THREE.DoubleSide, depthWrite: false,
  }), [])
  const pRef = useRef<THREE.Mesh>(null)
  useFrame(({ clock }) => {
    if (!pRef.current) return
    const a = clock.elapsedTime * 1.1
    pRef.current.position.set(Math.cos(a) * 0.79, Math.sin(a) * 0.79 * 0.45, Math.sin(a) * 0.2)
  })
  return (
    <group>
      <mesh geometry={ring} material={ringMat} rotation={[-Math.PI / 2.4, 0, 0]} />
      <mesh geometry={sunGeom} material={sunMat} />
      <mesh ref={pRef} geometry={planetGeom} material={planetMat} />
    </group>
  )
}

// A static parametric curve (sine) — "graph a function / show a sine wave".
function SimGraph() {
  const axes = useMemo(() => {
    const g = new THREE.BufferGeometry()
    g.setAttribute('position', new THREE.BufferAttribute(new Float32Array([
      -1.1, 0, 0, 1.1, 0, 0,   0, -0.8, 0, 0, 0.8, 0,
    ]), 3))
    return g
  }, [])
  const curve = useMemo(() => {
    const g = new THREE.BufferGeometry(); const pts: number[] = []
    for (let s = 0; s <= 120; s++) {
      const x = -1 + (s / 120) * 2
      pts.push(x, Math.sin(x * Math.PI * 2) * 0.55, 0)
    }
    g.setAttribute('position', new THREE.BufferAttribute(new Float32Array(pts), 3))
    return g
  }, [])
  return (
    <group>
      <line>
        <bufferGeometry attach="geometry" {...axes} />
        <lineBasicMaterial attach="material" color={SIM_NEUTRAL} transparent opacity={0.35} />
      </line>
      <line>
        <bufferGeometry attach="geometry" {...curve} />
        <lineBasicMaterial attach="material" color={SIM_ACCENT} />
      </line>
    </group>
  )
}

// A flowing 3D vector field — arrows that pulse along their direction.
// "show vectors / vector field".
function SimVectors() {
  const N = 5
  const arrows = useMemo(() => {
    const list: { pos: THREE.Vector3; dir: THREE.Vector3 }[] = []
    for (let x = 0; x < N; x++) for (let y = 0; y < N; y++) {
      const px = (x - (N - 1) / 2) * 0.34, py = (y - (N - 1) / 2) * 0.34
      // a swirling field: dir = perpendicular-ish to radius
      const dir = new THREE.Vector3(-py, px, 0.0).normalize()
      list.push({ pos: new THREE.Vector3(px, py, 0), dir })
    }
    return list
  }, [])
  const grp = useRef<THREE.Group>(null)
  useFrame(({ clock }) => {
    if (grp.current) grp.current.rotation.z = Math.sin(clock.elapsedTime * 0.3) * 0.15
  })
  return (
    <group ref={grp}>
      {arrows.map((a, i) => {
        const end = a.pos.clone().add(a.dir.clone().multiplyScalar(0.22))
        const g = new THREE.BufferGeometry().setFromPoints([a.pos, end])
        return (
          <group key={i}>
            <line>
              <primitive object={g} attach="geometry" />
              <lineBasicMaterial attach="material" color={SIM_ACCENT} transparent opacity={0.85} />
            </line>
            <mesh position={end.toArray()}>
              <sphereGeometry args={[0.025, 8, 8]} />
              <meshBasicMaterial color={SIM_ACCENT} />
            </mesh>
          </group>
        )
      })}
    </group>
  )
}

// A rotating DNA double helix with base-pair rungs. "show DNA / explain DNA".
function SimDNA() {
  const grp = useRef<THREE.Group>(null)
  const { strandA, strandB, rungs } = useMemo(() => {
    const a: number[] = [], b: number[] = [], r: { p1: THREE.Vector3; p2: THREE.Vector3 }[] = []
    const turns = 2.4, steps = 60, R = 0.34, H = 1.6
    for (let s = 0; s <= steps; s++) {
      const t = s / steps
      const ang = t * Math.PI * 2 * turns
      const y = (t - 0.5) * H
      const p1 = new THREE.Vector3(Math.cos(ang) * R, y, Math.sin(ang) * R)
      const p2 = new THREE.Vector3(Math.cos(ang + Math.PI) * R, y, Math.sin(ang + Math.PI) * R)
      a.push(p1.x, p1.y, p1.z); b.push(p2.x, p2.y, p2.z)
      if (s % 5 === 0) r.push({ p1, p2 })
    }
    return {
      strandA: new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(new Float32Array(a), 3)),
      strandB: new THREE.BufferGeometry().setAttribute('position', new THREE.BufferAttribute(new Float32Array(b), 3)),
      rungs: r,
    }
  }, [])
  useFrame(({ clock }) => { if (grp.current) grp.current.rotation.y = clock.elapsedTime * 0.6 })
  return (
    <group ref={grp}>
      <line><primitive object={strandA} attach="geometry" /><lineBasicMaterial attach="material" color={SIM_ACCENT} /></line>
      <line><primitive object={strandB} attach="geometry" /><lineBasicMaterial attach="material" color="#a8d8b0" /></line>
      {rungs.map((rg, i) => {
        const g = new THREE.BufferGeometry().setFromPoints([rg.p1, rg.p2])
        return <line key={i}><primitive object={g} attach="geometry" /><lineBasicMaterial attach="material" color={SIM_NEUTRAL} transparent opacity={0.4} /></line>
      })}
    </group>
  )
}

// An animated compounding market-growth curve drawing itself. "show market growth".
function SimMarket() {
  const full = useMemo(() => {
    const pts: THREE.Vector3[] = []
    for (let s = 0; s <= 100; s++) {
      const x = -1 + (s / 100) * 2
      // compounding curve with a little noise
      const y = -0.6 + Math.pow(1.9, (s / 100) * 2.2) * 0.18 + Math.sin(s * 0.6) * 0.03
      pts.push(new THREE.Vector3(x, Math.min(0.8, y), 0))
    }
    return pts
  }, [])
  const geom = useMemo(() => new THREE.BufferGeometry(), [])
  const axes = useMemo(() => new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(-1.05, -0.65, 0), new THREE.Vector3(1.05, -0.65, 0),
    new THREE.Vector3(-1.0, -0.7, 0), new THREE.Vector3(-1.0, 0.85, 0),
  ]), [])
  useFrame(({ clock }) => {
    const draw = Math.min(1, (clock.elapsedTime % 6) / 4)   // redraw loop
    const n = Math.max(2, Math.floor(full.length * draw))
    geom.setFromPoints(full.slice(0, n))
  })
  return (
    <group>
      <lineSegments><primitive object={axes} attach="geometry" /><lineBasicMaterial attach="material" color={SIM_NEUTRAL} transparent opacity={0.3} /></lineSegments>
      <line><primitive object={geom} attach="geometry" /><lineBasicMaterial attach="material" color={SIM_ACCENT} /></line>
    </group>
  )
}

// ─── The orchestrator: per-frame physics + hand interaction ────────────────
function ObjectShell({ o }: { o: SObj }) {
  const ref = useRef<THREE.Group>(null)
  useFrame((_, dt) => {
    if (!ref.current) return
    const g = ref.current
    g.position.copy(o.pos)
    g.quaternion.copy(o.quat)
    const age = Math.min(1, (performance.now() - o.born) / 520)
    const intro = 1 - Math.pow(1 - age, 3)
    const die = o.dying ? Math.min(1, (performance.now() - (o.dyingSince || performance.now())) / 380) : 0
    const s = o.scale * intro * (1 - die)
    g.scale.setScalar(Math.max(0.0001, s))
    // gentle idle spin only when not grabbed
    if (o.grab === 'free') {
      const e = new THREE.Euler().setFromQuaternion(o.quat)
      e.x += o.spin.x * dt; e.y += o.spin.y * dt; e.z += o.spin.z * dt
      o.quat.setFromEuler(e)
    }
  })
  return (
    <>
    <group ref={ref}>
      {o.type === 'brain' && <Brain o={o} />}
      {o.type === 'globe' && <Globe o={o} />}
      {o.type === 'cube' && <Cube o={o} />}
      {o.type === 'sphere' && <Sphere o={o} />}
      {o.type === 'torus' && <Torus o={o} />}
      {o.type === 'memory' && <Memory o={o} />}
      {o.type === 'sim' && <Sim o={o} />}
    </group>
    {/* Handle rendered OUTSIDE the scaled body so giant stretches don't yank
        it out of reach. Position set in world space inside HoloHandle. */}
    {o.type !== 'memory' && <HoloHandle o={o} />}
    {o.type !== 'memory' && <ModeAffordances o={o} />}
    </>
  )
}

export default function SpatialObjects() {
  // re-render list when objects change (mutated outside React)
  const [, tick] = useTick()
  useEffect(() => {
    const l = () => tick()
    listeners.add(l); return () => { listeners.delete(l) }
  }, [tick])

  // Grab/pluck confirmation now lives in the hand tracker's grip state
  // machine (dwell + hysteresis), so no raw pinch thresholds are needed here.

  useFrame((_, dt) => {
    const now = performance.now()
    const hA = getHand(); const hB = getHandB()
    // CONFIDENCE-GATED presence: a hand only "counts" for manipulation when
    // it's both present AND confidently tracked. This is the single biggest
    // guard against false grabs / drift / spazzing during tracking loss.
    const aOn = hA.present > 0.4 && hA.confidence > 0.45
    const bOn = hB.present > 0.4 && hB.confidence > 0.45
    const aPos = aOn ? screenToWorld(hA.ix, hA.iy, hA.depth) : null
    const bPos = bOn ? screenToWorld(hB.ix, hB.iy, hB.depth) : null
    const m = mode.kind

    // ── Voice-gated MODE on the focused object ────────────────────────────
    // Stretch: two-hand spread is the natural gesture, but we fall back to
    // SINGLE-HAND distance-from-object when only one hand is reliably seen
    // (hand detection drops in/out — this keeps it always responsive).
    if (m === 'stretch') {
      const o = focusedObject()
      // TWO-HAND ONLY: pull your hands apart to grow, together to shrink.
      // No single-hand fallback (that caused the brain to collapse). Never
      // engages mid-spawn, never shrinks below a sane floor, and freezes in
      // place the instant a hand leaves frame.
      if (o && now - o.born > 720) {
        if (aOn && bOn && aPos && bPos) {
          const cur = aPos.distanceTo(bPos)
          if (o.grab !== 'two') {
            // ENGAGE cleanly from the current size
            o.grab = 'two'
            o.variant = 'two-hand'
            o.baseSpan = Math.max(0.25, cur)
            o.baseScale = o.scale
          }
          const want = Math.max(0.4, Math.min(20.0, o.baseScale * (cur / o.baseSpan)))
          o.scale += (want - o.scale) * Math.min(1, dt * 8)
        }
        // both hands not present → hold size, await re-engage (no shrink)
        else if (o.grab === 'two') { o.grab = 'free' }
      }
    }
    // ROTATE — INCREMENTAL, maps to how you move your hands in real time.
    // Two hands (hold the object between them): twisting the line between your
    // hands rolls it; moving both hands together yaws/pitches it. Single hand:
    // drag = yaw + pitch. Rotation accumulates frame-to-frame so it tracks you.
    if (m === 'rotate' && aOn) {
      const o = focusedObject()
      if (o) {
        o.grab = 'two'
        if (bOn && aPos && bPos) {
          const ang = Math.atan2(bPos.y - aPos.y, bPos.x - aPos.x)
          const avgX = (aPos.x + bPos.x) / 2, avgY = (aPos.y + bPos.y) / 2
          if (o.rotLast) {
            let dRoll = ang - o.rotLast.ang
            if (dRoll > Math.PI) dRoll -= 2 * Math.PI
            if (dRoll < -Math.PI) dRoll += 2 * Math.PI
            const dYaw = (avgX - o.rotLast.x) * 1.3
            const dPitch = (avgY - o.rotLast.y) * 1.3
            const q = new THREE.Quaternion().setFromEuler(
              new THREE.Euler(-dPitch, dYaw, -dRoll * 0.6, 'XYZ'))
            o.quat.premultiply(q)
          }
          o.rotLast = { ang, x: avgX, y: avgY }
        } else if (aPos) {
          if (o.rotLast) {
            const dYaw = (aPos.x - o.rotLast.x) * 1.5
            const dPitch = (aPos.y - o.rotLast.y) * 1.5
            const q = new THREE.Quaternion().setFromEuler(
              new THREE.Euler(-dPitch, dYaw, 0, 'XYZ'))
            o.quat.premultiply(q)
          }
          o.rotLast = { ang: 0, x: aPos.x, y: aPos.y }
        }
      }
    }
    // PLUCK — seamless: in pluck mode, CLOSE your hand near the brain and the
    // nearest memory attaches to your hand and follows it (like grabbing a real
    // thing). OPEN your hand to drop it wherever you are. No launch, no teleport.
    const aGrabNow = aOn && (hA.grip > 0.5 || hA.openness < 0.26)
    if (m === 'pluck' && aOn && aGrabNow && aPos) {
      let bestPt: THREE.Vector3 | null = null
      let bestK = -1
      let bestD = 9999
      let bestBrain: SObj | null = null
      for (const o of objects) {
        if (o.type !== 'brain' || !o.brainLocal) continue
        // memory-bearing particles only — ambient dust has no note to pluck
        const N = Math.min(o.brainLocal.length / 3, MEMORIES?.length ?? 0)
        for (let k = 0; k < N; k++) {
          const lx = o.brainLocal[k*3], ly = o.brainLocal[k*3+1], lz = o.brainLocal[k*3+2]
          const wx = lx * o.scale + o.pos.x
          const wy = ly * o.scale + o.pos.y
          const wz = lz * o.scale + o.pos.z
          const dx = wx - aPos.x, dy = wy - aPos.y, dz = wz - aPos.z
          const d = dx*dx + dy*dy + dz*dz
          if (d < bestD) { bestD = d; bestK = k; bestBrain = o }
        }
      }
      if (bestBrain && bestK >= 0 && bestD < 16) {
        bestPt = new THREE.Vector3(
          bestBrain.brainLocal![bestK*3] * bestBrain.scale + bestBrain.pos.x,
          bestBrain.brainLocal![bestK*3+1] * bestBrain.scale + bestBrain.pos.y,
          bestBrain.brainLocal![bestK*3+2] * bestBrain.scale + bestBrain.pos.z,
        )
      }
      if (bestPt) {
        const m2 = makeObj('memory', bestPt)
        const mem = MEMORIES && bestK >= 0 && bestK < MEMORIES.length ? MEMORIES[bestK] : null
        if (mem) { m2.label = mem.label; m2.memId = mem.id }
        // Attach to the hand immediately — the standard grab-hold loop below
        // will carry it with your hand and release it when you open up.
        m2.grab = 'one'
        m2.off.copy(m2.pos).sub(aPos)
        objects.push(m2)
        listeners.forEach(l => l())
        // Fetch the REAL note content so the memory has substance — what you
        // actually did / said that day, not just a title.
        if (mem && mem.id) {
          m2.memLoading = true
          fetch(`/api/memory?id=${encodeURIComponent(mem.id)}`).then(r => r.json()).then(j => {
            m2.memLoading = false
            if (j && j.ok) {
              m2.label = j.title || m2.label
              m2.memText = (j.text || '').trim()
              m2.memDay = j.day || ''
              m2.memTags = j.tags || []; m2.memConns = j.connections || []; m2.memConnCount = j.connection_count || 0
            }
            listeners.forEach(l => l())
          }).catch(() => { m2.memLoading = false })
        }
      }
      mode.kind = 'free'   // exit pluck — you're now holding the memory
    }

    for (const o of objects) {
      // Spawn-in toward scale=1 ONLY during the first ~700ms of life
      // (after that the user's stretch/freeze is the source of truth and
      // the object must NOT drift back to its default size). Dying always
      // lerps to 0 so the dismiss fade works.
      if (o.dying) {
        o.scale += (0 - o.scale) * Math.min(1, dt * 9)
      } else if (now - o.born < 700) {
        o.scale += (1 - o.scale) * Math.min(1, dt * 9)
      }

      // ── GRAB MODEL ── nothing moves unless you grab the HANDLE specifically.
      // The handle is a small FIXED-size target at the object's centre (shown
      // as the reticle). Bring your hand to it, CLOSE your hand to pick it up,
      // move it, OPEN your hand to release. A huge brain does NOT become a huge
      // grab zone — you must aim at the handle. Nothing is touch-grabbed.
      const GRAB_R = o.type === 'memory' ? 0.5 : 0.7   // small, fixed
      const dToObj = aPos ? aPos.distanceTo(o.pos) : 9999
      const near = aPos != null && dToObj < GRAB_R
      // "closing hand" = the CONFIRMED grip (dwell + hysteresis, the stable
      // signal) OR a clear fist. Tight fist threshold so a relaxed hand never
      // false-grabs. Only valid when the hand is confidently tracked.
      const aGrab = aOn && (hA.grip > 0.5 || hA.openness < 0.26)

      // Hover affordance (open hand near = "you can grab this"). Drives the
      // grab reticle. No magnetism/lean anymore — grab is explicit now.
      const hoverT = near && !aGrab && o.grab === 'free' ? 1 : 0
      o.hover = (o.hover ?? 0) + (hoverT - (o.hover ?? 0)) * Math.min(1, dt * 10)

      // ACQUIRE: open-or-any hand near + you close it → grab.
      if (o.grab === 'free' && m === 'free' && aOn && near && aGrab) {
        o.grab = 'one'
        o.off.copy(o.pos).sub(aPos!)   // keep relative offset so it doesn't snap
      }
      if (o.grab === 'one') {
        // GRACEFUL HOLD: tracking flicker must not drop it, but OPENING your
        // hand always does — even at lower confidence. Either signal (clear
        // open OR low grip + spread hand) is enough; we just need a reasonable
        // present-hand frame to interpret it.
        const present = hA.present > 0.35
        const openedDeliberately = present && (
          hA.grip < 0.35 ||          // confirmed grip released
          hA.openness > 0.45 ||      // fingers spread
          hA.pinch < 0.25            // raw pinch fully open
        )
        const trulyGone = hA.present < 0.2
        if (openedDeliberately || trulyGone) {
          o.grab = 'free'
          o.vel.set(0, 0, 0)
        } else {
          // Follow the hand even at lower confidence (raw point), so it tracks
          // smoothly through flickers instead of freezing/dropping.
          const hp = screenToWorld(hA.ix, hA.iy, hA.depth)
          const target = hp.add(o.off)
          const k = 1 - Math.pow(0.0006, dt)
          o.pos.lerp(target, k)
          o.vel.set(0, 0, 0)
        }
        continue
      }

      // Release: only on explicit mode exit. (Don't drop just because a
      // hand blinks — that's what was causing the twitch.) baseline +
      // variant clear too, so the NEXT stretch re-engages cleanly from
      // wherever you froze it.
      if (o.grab === 'two' && m === 'free') {
        o.grab = 'free'; o.variant = undefined; o.rotLast = undefined
      }

      // Free flight — inertia + gentle settle.
      if (!o.dying) {
        o.pos.addScaledVector(o.vel, dt)
        o.vel.multiplyScalar(Math.pow(0.18, dt))
      }
      if (o.dying && !o.dyingSince) o.dyingSince = now
    }
    // retire faded
    for (let i = objects.length - 1; i >= 0; i--) {
      const o = objects[i]
      if (o.dyingSince && now - o.dyingSince > 500) {
        objects.splice(i, 1); listeners.forEach(l => l())
      }
    }
  })

  return (
    <group>
      <PrewarmRig />
      {objects.map(o => <ObjectShell key={o.id} o={o} />)}
    </group>
  )
}

// ─── Prewarm ─────────────────────────────────────────────────────────────────
// Mounts one HIDDEN instance of every object type at boot and asks the
// renderer to compile all their shader programs (gl.compile walks invisible
// objects too). Without this, the FIRST spawn of each type pays shader
// compilation as a visible hitch mid-experience.
function PrewarmRig() {
  const { gl, scene, camera } = useThree()
  const [done, setDone] = useState(false)
  const warmObjs = useMemo(() => (
    (['brain', 'globe', 'cube', 'sphere', 'torus'] as SpatialType[]).map(t => {
      const o = makeObj(t, new THREE.Vector3(0, 0, 0))
      o.scale = 0.001
      return o
    })
  ), [])
  useEffect(() => {
    if (done) return
    // Next tick: children are mounted into the scene graph → compile all.
    const t = window.setTimeout(() => {
      try { gl.compile(scene, camera) } catch { /* never fatal */ }
      setDone(true)
    }, 80)
    return () => window.clearTimeout(t)
  }, [done, gl, scene, camera])
  if (done) return null
  return (
    <group visible={false}>
      {warmObjs.map(o => (
        <group key={o.type}>
          {o.type === 'brain' && <Brain o={o} />}
          {o.type === 'globe' && <Globe o={o} />}
          {o.type === 'cube' && <Cube o={o} />}
          {o.type === 'sphere' && <Sphere o={o} />}
          {o.type === 'torus' && <Torus o={o} />}
        </group>
      ))}
    </group>
  )
}

