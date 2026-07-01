// Face tracker — runs on the SHARED webcam stream and exposes a smoothed,
// normalized head position. Drives the head-coupled parallax effect ("portal"
// look) so the 3D scene shifts as you move your head, making depth feel real.
//
// Lightweight: a single MediaPipe FaceLandmarker, one detection per frame,
// nose-tip (landmark 1) as the head anchor. Fully local (model in /models/).

import { FilesetResolver, FaceLandmarker } from '@mediapipe/tasks-vision'
import { getHandStream } from './handTracker'

let landmarker: FaceLandmarker | null = null
let video: HTMLVideoElement | null = null
let ready = false
let requested = false
let lastVideoTime = -1
let lastSeen = 0

// Head position normalized to [-1..1]:
//   x: +1 = head tilted/moved RIGHT, -1 = LEFT (mirrored to match the webcam)
//   y: +1 = head UP, -1 = DOWN
//   z: 0 far … 1 near (from apparent face size)
const head = { x: 0, y: 0, z: 0.4, present: 0 }
const target = { x: 0, y: 0, z: 0.4, present: 0 }
let lastTick = 0

export function getHead() { return head }

export async function ensureFace(): Promise<void> {
  if (requested) return
  requested = true
  try {
    const fileset = await FilesetResolver.forVisionTasks('/mediapipe-wasm')
    landmarker = await FaceLandmarker.createFromOptions(fileset, {
      baseOptions: {
        modelAssetPath: '/models/face_landmarker.task',
        delegate: 'GPU',
      },
      runningMode: 'VIDEO',
      numFaces: 1,
      minFaceDetectionConfidence: 0.5,
      minFacePresenceConfidence: 0.5,
      minTrackingConfidence: 0.5,
    })
    // Reuse the hand-tracker's video element if it's open — saves a camera.
    const stream = getHandStream()
    if (stream) {
      video = document.createElement('video')
      video.srcObject = stream
      video.muted = true
      video.playsInline = true
      await video.play()
      ready = true
      console.log('[CORVUS Face] face tracker online (parallax)')
    }
  } catch (e) {
    console.warn('[CORVUS Face] face tracking unavailable', e)
    ready = false
  }
}

// Call once per frame. Runs detection if a new video frame is available and
// eases the public head state toward the latest target — calm, never jittery.
export function sampleFace(): void {
  const now = performance.now()
  const dt = lastTick ? Math.min(0.05, (now - lastTick) / 1000) : 0.016
  lastTick = now

  if (ready && landmarker && video && video.readyState >= 2 && video.currentTime !== lastVideoTime) {
    lastVideoTime = video.currentTime
    try {
      const res = landmarker.detectForVideo(video, now)
      const lm = res.faceLandmarks?.[0]
      if (lm && lm.length > 10) {
        // Nose tip is landmark 1 — stable head anchor.
        const nose = lm[1]
        // Face size from eyes (33, 263) gives depth proxy.
        const le = lm[33], re = lm[263]
        const eyeSpan = (le && re) ? Math.hypot(re.x - le.x, re.y - le.y) : 0.1
        target.x = Math.max(-1, Math.min(1, -(nose.x - 0.5) * 2.2))  // mirrored
        target.y = Math.max(-1, Math.min(1, (0.5 - nose.y) * 2.2))
        target.z = Math.max(0, Math.min(1, (eyeSpan - 0.06) / 0.14))
        target.present = 1
        lastSeen = now
      }
    } catch { /* transient detection failure */ }
  }
  if (now - lastSeen > 350) target.present = 0

  // HEAVY smoothing — parallax must feel calm, never twitchy. ~6Hz cutoff.
  const k = 1 - Math.pow(0.04, dt)
  head.x += (target.x - head.x) * k
  head.y += (target.y - head.y) * k
  head.z += (target.z - head.z) * (1 - Math.pow(0.06, dt))
  head.present += (target.present - head.present) * (1 - Math.pow(0.05, dt))
}

export function faceActive(): boolean { return ready }
