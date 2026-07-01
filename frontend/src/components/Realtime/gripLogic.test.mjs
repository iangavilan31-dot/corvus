// Headless stress test for the grip confirmation state machine.
// Run: node src/components/Realtime/gripLogic.test.mjs
// Validates the logic that prevents false grabs / misfires / drops — the
// bugs that ruin interaction "feel" — deterministically, no camera needed.

// Mirror of gripLogic.ts (kept in sync; .ts can't be imported directly in node
// without a loader). If you change gripLogic.ts thresholds, update here too.
const GRIP_ON = 0.62, GRIP_OFF = 0.40, GRIP_DWELL_MS = 110, RELEASE_DWELL_MS = 90
const makeGripState = () => ({ latched: false, since: 0 })
function stepGrip(s, pinch, present, now) {
  if (present < 0.4) { s.latched = false; s.since = 0; return false }
  if (!s.latched) {
    if (pinch >= GRIP_ON) { if (!s.since) s.since = now; if (now - s.since >= GRIP_DWELL_MS) { s.latched = true; s.since = 0 } }
    else s.since = 0
  } else {
    if (pinch <= GRIP_OFF) { if (!s.since) s.since = now; if (now - s.since >= RELEASE_DWELL_MS) { s.latched = false; s.since = 0 } }
    else s.since = 0
  }
  return s.latched
}

// ── test harness ─────────────────────────────────────────────────────────────
let passed = 0, failed = 0
const ok = (name, cond) => { if (cond) { passed++; console.log('  PASS', name) } else { failed++; console.log('  FAIL', name) } }
// run a pinch sequence sampled every `dtMs`; returns final grip + max grip seen
function run(seq, dtMs = 16) {
  const s = makeGripState(); let t = 0; let everGrabbed = false; let last = false
  for (const { pinch, present = 1, ms } of seq) {
    for (let e = 0; e < ms; e += dtMs) { last = stepGrip(s, pinch, present, t); if (last) everGrabbed = true; t += dtMs }
  }
  return { last, everGrabbed }
}

console.log('GRIP STATE MACHINE — stress test\n')

// 1. Open hand never grabs.
ok('open hand never grips', !run([{ pinch: 0.1, ms: 1000 }]).everGrabbed)

// 2. Noise flicker (brief spikes above ON, <dwell) never engages.
ok('noisy pinch flicker never false-triggers', !run([
  { pinch: 0.1, ms: 100 }, { pinch: 0.9, ms: 60 }, { pinch: 0.1, ms: 100 },
  { pinch: 0.8, ms: 50 }, { pinch: 0.1, ms: 200 },
]).everGrabbed)

// 3. Deliberate sustained pinch engages (held past dwell).
ok('sustained pinch engages', run([{ pinch: 0.9, ms: 400 }]).last === true)

// 4. Engage then open → releases.
ok('open after grip releases', run([
  { pinch: 0.9, ms: 400 }, { pinch: 0.05, ms: 300 },
]).last === false)

// 5. GRACEFUL HOLD: a brief un-pinch dip (< release dwell) does NOT drop grip.
ok('brief dip mid-hold does NOT release', run([
  { pinch: 0.9, ms: 400 },   // engage
  { pinch: 0.2, ms: 60 },    // 60ms dip < 90ms release dwell
  { pinch: 0.9, ms: 200 },   // back to gripping
]).last === true)

// 6. Hysteresis: pinch sitting between OFF and ON neither engages nor (once
//    gripping) releases — no chatter.
ok('mid-zone after grip stays gripped (no chatter)', run([
  { pinch: 0.9, ms: 400 },   // engage
  { pinch: 0.5, ms: 500 },   // between OFF(0.4) and ON(0.62)
]).last === true)
ok('mid-zone from open stays open', !run([{ pinch: 0.5, ms: 1000 }]).everGrabbed)

// 7. Tracking loss force-releases.
ok('tracking loss releases grip', run([
  { pinch: 0.9, ms: 400 }, { pinch: 0.9, present: 0, ms: 100 },
]).last === false)

console.log(`\n${passed} passed, ${failed} failed`)
process.exit(failed ? 1 : 0)
