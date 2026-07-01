// Shared hand tracker — one webcam stream + one MediaPipe HandLandmarker for
// the whole spatial layer. Mirrors the audioAnalyser pattern: ensureHands()
// once, sampleHands() per frame, getHand() reads a heavily-eased state so all
// motion feels weighted and inertial (never twitchy).
//
// Everything runs locally: wasm from /mediapipe-wasm, model from /models.
// The camera is only opened when ensureHands() is explicitly called (the
// user enables it) — never on load.

import { FilesetResolver, HandLandmarker } from '@mediapipe/tasks-vision'
import { makeGripState, stepGrip } from './gripLogic'

export interface HandState {
  present: number   // 0 absent … 1 fully present (eased, never snaps)
  x: number         // -1 (left) … 1 (right), mirrored for natural control
  y: number         // -1 (down) … 1 (up)
  depth: number     // 0 far … 1 near (from apparent hand size)
  pinch: number     // 0 open … 1 thumb+index pinched (smoothed ANALOG — for ring radius etc.)
  grip: number      // 0 … 1 CONFIRMED pinch (dwell + hysteresis — for TRIGGERING actions)
  openness: number  // 0 fist … 1 spread hand
  confidence: number// 0 … 1 tracking confidence (drives graceful degradation)
  ix: number; iy: number   // index-tip, same mirrored -1..1 space
  tx: number; ty: number   // thumb-tip
}

const mk = (): HandState => ({ present: 0, x: 0, y: 0, depth: 0.3, pinch: 0, grip: 0, openness: 0.5, confidence: 0, ix: 0, iy: 0, tx: 0, ty: 0 })
const eased = mk(), target = mk()       // hand A (primary)
const easedB = mk(), targetB = mk()     // hand B (second hand)

// Full 21-landmark skeletons (normalised, mirrored x). Lightly smoothed.
export type Pt = { x: number; y: number }
const skelA: Pt[] = Array.from({ length: 21 }, () => ({ x: 0, y: 0 }))
const skelB: Pt[] = Array.from({ length: 21 }, () => ({ x: 0, y: 0 }))
let skelAon = false, skelBon = false
// MediaPipe hand bone connections.
export const HAND_BONES: [number, number][] = [
  [0,1],[1,2],[2,3],[3,4],          // thumb
  [0,5],[5,6],[6,7],[7,8],          // index
  [5,9],[9,10],[10,11],[11,12],     // middle
  [9,13],[13,14],[14,15],[15,16],   // ring
  [13,17],[17,18],[18,19],[19,20],  // pinky
  [0,17],                            // palm base
]

let landmarker: HandLandmarker | null = null
let video: HTMLVideoElement | null = null
let stream: MediaStream | null = null
let requested = false
let ready = false
let lastVideoTime = -1
let lastSeen = 0
let lastSeenB = 0
let lastTick = 0

// ── Trust-layer tuning ───────────────────────────────────────────────────────
const CONF_FLOOR = 0.55        // reject frames below this detection score
const CONF_DECAY = 120         // ms unseen before confidence starts fading
const PRESENCE_TIMEOUT = 400   // ms unseen before the hand is "gone"
// Confirmed-grip state machines (dwell + hysteresis) — pure logic lives in
// gripLogic.ts so it can be stress-tested headlessly.
const gripA = makeGripState()
const gripB = makeGripState()

// ── One-Euro filter ─────────────────────────────────────────────────────────
// The standard low-latency / low-jitter filter for noisy interactive signals
// (Casiez et al.). Smooths hard when the hand is still (kills tremor) and
// barely smooths when the hand moves fast (kills lag) — fixes the "swimming"
// feel that fixed exponential easing produced.
class OneEuro {
  private xPrev = 0
  private dxPrev = 0
  private init = false
  constructor(private minCutoff = 1.7, private beta = 0.5, private dCutoff = 1.0) {}
  private alpha(cutoff: number, dt: number) {
    const tau = 1 / (2 * Math.PI * cutoff)
    return 1 / (1 + tau / dt)
  }
  reset() { this.init = false }
  filter(x: number, dt: number) {
    if (dt <= 0) dt = 1 / 60
    if (!this.init) { this.xPrev = x; this.dxPrev = 0; this.init = true; return x }
    const dx = (x - this.xPrev) / dt
    const aD = this.alpha(this.dCutoff, dt)
    const dxHat = aD * dx + (1 - aD) * this.dxPrev
    const cutoff = this.minCutoff + this.beta * Math.abs(dxHat)
    const aX = this.alpha(cutoff, dt)
    const xHat = aX * x + (1 - aX) * this.xPrev
    this.xPrev = xHat
    this.dxPrev = dxHat
    return xHat
  }
}
// Position: snappier (lower minCutoff floor, strong speed adaptivity).
const fX = new OneEuro(1.5, 0.9)
const fY = new OneEuro(1.5, 0.9)
const fIx = new OneEuro(2.4, 1.1), fIy = new OneEuro(2.4, 1.1)
const fTx = new OneEuro(2.4, 1.1), fTy = new OneEuro(2.4, 1.1)
const fXB = new OneEuro(1.5, 0.9), fYB = new OneEuro(1.5, 0.9)
const fIxB = new OneEuro(2.4, 1.1), fIyB = new OneEuro(2.4, 1.1)
const fTxB = new OneEuro(2.4, 1.1), fTyB = new OneEuro(2.4, 1.1)

export function handsActive(): boolean {
  return ready
}

// Grab the CURRENT webcam frame as a base64 JPEG — used by "Explain Reality"
// (point camera at homework/whiteboard/book → CORVUS understands it). Reuses
// the already-open hand-tracker video; no second camera. Mirrored to match
// what the user sees on screen.
export function captureFrame(maxW = 1024, quality = 0.82): string | null {
  if (!video || video.readyState < 2) return null
  const vw = video.videoWidth || 640, vh = video.videoHeight || 480
  const scale = Math.min(1, maxW / vw)
  const w = Math.round(vw * scale), h = Math.round(vh * scale)
  const c = document.createElement('canvas')
  c.width = w; c.height = h
  const cx = c.getContext('2d')
  if (!cx) return null
  cx.drawImage(video, 0, 0, w, h)            // raw (un-mirrored) — best for OCR
  try { return c.toDataURL('image/jpeg', quality).split(',')[1] || null }
  catch { return null }
}

// The live camera stream (shared) so a dimmed environmental backdrop can
// reuse it without opening the camera a second time.
export function getHandStream(): MediaStream | null {
  return stream
}

export async function ensureHands(): Promise<void> {
  if (requested) return
  requested = true
  try {
    const fileset = await FilesetResolver.forVisionTasks('/mediapipe-wasm')
    landmarker = await HandLandmarker.createFromOptions(fileset, {
      baseOptions: {
        modelAssetPath: '/models/hand_landmarker.task',
        delegate: 'GPU',
      },
      runningMode: 'VIDEO',
      numHands: 2,
      minHandDetectionConfidence: 0.5,
      minHandPresenceConfidence: 0.5,
      minTrackingConfidence: 0.5,
    })

    stream = await navigator.mediaDevices.getUserMedia({
      video: { width: 640, height: 480, facingMode: 'user' },
      audio: false,
    })
    video = document.createElement('video')
    video.srcObject = stream
    video.muted = true
    video.playsInline = true
    await video.play()
    ready = true
    console.log('[CORVUS Hands] hand tracker online')
  } catch (e) {
    console.warn('[CORVUS Hands] hand tracking unavailable', e)
    ready = false
  }
}

export function stopHands(): void {
  stream?.getTracks().forEach(t => t.stop())
  stream = null
  video = null
  ready = false
  requested = false
  target.present = 0
}

function dist(a: { x: number; y: number }, b: { x: number; y: number }) {
  return Math.hypot(a.x - b.x, a.y - b.y)
}

// Call once per frame BEFORE getHand(). Detects (when a fresh video frame is
// available) and eases the public state toward the latest target.
export function sampleHands(): void {
  const now = performance.now()
  const dt = lastTick ? Math.min(0.05, (now - lastTick) / 1000) : 0.016
  lastTick = now

  if (ready && landmarker && video && video.readyState >= 2 && video.currentTime !== lastVideoTime) {
    lastVideoTime = video.currentTime
    try {
      const res = landmarker.detectForVideo(video, now)
      const L = res.landmarks || []
      // Per-hand detection confidence (handedness category score). Used to
      // GATE updates — a low-confidence frame must not yank the interaction.
      const conf = (res.handedness || res.handednesses || []) as Array<Array<{ score?: number }>>
      // Order hands left→right by wrist x so A/B stay spatially stable.
      const idxOrder = L.map((_, i) => i).sort((a, b) => L[a][0].x - L[b][0].x)
      const ia = idxOrder[0], ib = idxOrder[1]
      const a = ia != null ? L[ia] : null
      const b = ib != null ? L[ib] : null
      const ca = ia != null && conf[ia]?.[0]?.score != null ? conf[ia][0].score! : 0.9
      const cb = ib != null && conf[ib]?.[0]?.score != null ? conf[ib][0].score! : 0.9
      // CONFIDENCE GATE: only accept a hand whose detection score clears the
      // floor. Below it, we DON'T update the target — we keep the last good
      // pose so a flickery low-confidence frame can't cause a visual spasm.
      if (a && a.length >= 21 && ca >= CONF_FLOOR) { extract(a, target, ca); fillSkel(a, skelA); skelAon = true; lastSeen = now }
      if (b && b.length >= 21 && cb >= CONF_FLOOR) { extract(b, targetB, cb); fillSkel(b, skelB); skelBon = true; lastSeenB = now }
    } catch { /* transient detect failure — keep last target (graceful) */ }
  }

  // GRACEFUL DEGRADATION: when a hand hasn't been confidently seen, we do NOT
  // snap state to zero. We let confidence decay so affordances fade calmly,
  // and only after a longer grace window do we mark it absent. No spasms.
  if (now - lastSeen > CONF_DECAY) target.confidence = Math.max(0, target.confidence - dt * 2.2)
  if (now - lastSeenB > CONF_DECAY) targetB.confidence = Math.max(0, targetB.confidence - dt * 2.2)
  if (now - lastSeen > PRESENCE_TIMEOUT) { target.present = 0; skelAon = false }
  if (now - lastSeenB > PRESENCE_TIMEOUT) { targetB.present = 0; skelBon = false }

  const kSlow = 1 - Math.pow(0.02, dt)
  const kFast = 1 - Math.pow(0.05, dt)
  easeHand(eased, target, dt, kSlow, kFast, fX, fY, fIx, fIy, fTx, fTy)
  easeHand(easedB, targetB, dt, kSlow, kFast, fXB, fYB, fIxB, fIyB, fTxB, fTyB)
  // Confirmed-grip state machines (dwell + hysteresis) — computed on the
  // SMOOTHED pinch so noise can't flip the latch. This is what callers should
  // read to TRIGGER actions (grab/select), instead of a raw threshold.
  eased.grip  += ((stepGrip(gripA, eased.pinch,  eased.present, now) ? 1 : 0) - eased.grip)  * kFast
  easedB.grip += ((stepGrip(gripB, easedB.pinch, easedB.present, now) ? 1 : 0) - easedB.grip) * kFast
}

// MediaPipe landmarks: 4 = thumb tip, 8 = index tip, 0 = wrist, 9 = middle
// MCP. Interaction point = pinch point (thumb↔index midpoint), NOT palm.
function extract(lm: { x: number; y: number }[], tgt: HandState, conf = 0.9) {
  const thumb = lm[4], index = lm[8]
  const px = (thumb.x + index.x) * 0.5
  const py = (thumb.y + index.y) * 0.5
  const handSize = dist(lm[0], lm[9]) || 0.001
  const pinchRaw = dist(thumb, index) / handSize
  const palm = { x: (lm[0].x + lm[5].x + lm[9].x + lm[13].x + lm[17].x) / 5,
                 y: (lm[0].y + lm[5].y + lm[9].y + lm[13].y + lm[17].y) / 5 }
  let spread = 0
  for (const t of [8, 12, 16, 20]) spread += dist(lm[t], palm)
  spread = spread / 4 / handSize
  tgt.x = Math.max(-1, Math.min(1, -(px - 0.5) * 1.85))   // mirrored
  tgt.y = Math.max(-1, Math.min(1, (0.5 - py) * 1.85))
  tgt.ix = -(index.x - 0.5) * 1.85
  tgt.iy = (0.5 - index.y) * 1.85
  tgt.tx = -(thumb.x - 0.5) * 1.85
  tgt.ty = (0.5 - thumb.y) * 1.85
  tgt.depth = Math.max(0, Math.min(1, (handSize - 0.06) / 0.18))
  tgt.pinch = Math.max(0, Math.min(1, 1 - (pinchRaw - 0.18) / 0.50))
  tgt.openness = Math.max(0, Math.min(1, (spread - 0.7) / 1.1))
  tgt.confidence = conf
  tgt.present = 1
}

// Copy 21 landmarks (mirrored x, raw normalised) with light smoothing so
// the skeleton overlay is steady but still responsive.
function fillSkel(lm: { x: number; y: number }[], dst: Pt[]) {
  for (let i = 0; i < 21; i++) {
    const mx = 1 - lm[i].x, my = lm[i].y
    dst[i].x += (mx - dst[i].x) * 0.5
    dst[i].y += (my - dst[i].y) * 0.5
  }
}

export function getSkeleton(): { a: Pt[] | null; b: Pt[] | null } {
  return { a: skelAon ? skelA : null, b: skelBon ? skelB : null }
}

function easeHand(
  e: HandState, t: HandState, dt: number, kSlow: number, kFast: number,
  fx: OneEuro, fy: OneEuro, fix: OneEuro, fiy: OneEuro, ftx: OneEuro, fty: OneEuro,
) {
  if (t.present > 0.5) {
    e.x = fx.filter(t.x, dt); e.y = fy.filter(t.y, dt)
    e.ix = fix.filter(t.ix, dt); e.iy = fiy.filter(t.iy, dt)
    e.tx = ftx.filter(t.tx, dt); e.ty = fty.filter(t.ty, dt)
  } else {
    fx.reset(); fy.reset(); fix.reset(); fiy.reset(); ftx.reset(); fty.reset()
  }
  e.present    += (t.present    - e.present)    * kSlow
  e.depth      += (t.depth      - e.depth)      * kSlow
  e.pinch      += (t.pinch      - e.pinch)      * kFast
  e.openness   += (t.openness   - e.openness)   * kSlow
  e.confidence += (t.confidence - e.confidence) * kSlow
}

export function getHand(): HandState { return eased }
export function getHandB(): HandState { return easedB }

// CONFIRMED grip for triggering actions — true only after a deliberate,
// dwelled pinch (won't misfire on a flicker). Prefer this over `pinch > x`.
export function isGripping(hand: 'a' | 'b' = 'a'): boolean {
  return (hand === 'a' ? eased.grip : easedB.grip) > 0.5
}
// Tracking confidence 0..1 — UI can fade affordances calmly when it dips
// instead of snapping, so a brief tracking loss never reads as a glitch.
export function handConfidence(hand: 'a' | 'b' = 'a'): number {
  return hand === 'a' ? eased.confidence : easedB.confidence
}
// Screen-space gap between the two hands' interaction points, 0..~1.4
// (normalised). Used for two-hand resize. -1 when both not present.
export function twoHandSpan(): number {
  if (eased.present < 0.4 || easedB.present < 0.4) return -1
  return Math.hypot(eased.x - easedB.x, eased.y - easedB.y)
}
