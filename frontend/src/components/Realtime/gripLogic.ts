// gripLogic — the PURE grip confirmation state machine, extracted so it can be
// unit/stress-tested without a browser or camera. This is the logic that
// decides "is the user deliberately gripping" from a noisy pinch signal.
// Schmitt trigger (ON/OFF hysteresis) + dwell (must hold past a window) so:
//   - noise never false-triggers a grab
//   - a brief un-pinch mid-hold never drops the grip
// Used by handTracker at runtime; exercised by gripLogic.test.mjs in CI.

export const GRIP_ON = 0.62           // pinch must exceed this …
export const GRIP_OFF = 0.40          // … and drop below this to release
export const GRIP_DWELL_MS = 110      // …held past ON this long before engaging
export const RELEASE_DWELL_MS = 90    // …held past OFF this long before releasing

export interface GripState {
  latched: boolean      // currently confirmed-gripping?
  since: number         // when the current candidate edge started (0 = none)
}

export function makeGripState(): GripState {
  return { latched: false, since: 0 }
}

// Advance the machine one frame. Returns the confirmed grip boolean.
// `present` < 0.4 means the hand isn't tracked → force release.
export function stepGrip(s: GripState, pinch: number, present: number, now: number): boolean {
  if (present < 0.4) { s.latched = false; s.since = 0; return false }
  if (!s.latched) {
    if (pinch >= GRIP_ON) {
      if (!s.since) s.since = now
      if (now - s.since >= GRIP_DWELL_MS) { s.latched = true; s.since = 0 }
    } else { s.since = 0 }
  } else {
    if (pinch <= GRIP_OFF) {
      if (!s.since) s.since = now
      if (now - s.since >= RELEASE_DWELL_MS) { s.latched = false; s.since = 0 }
    } else { s.since = 0 }
  }
  return s.latched
}
