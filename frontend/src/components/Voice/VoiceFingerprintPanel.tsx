import { useEffect, useRef, useState } from 'react'

interface FingerprintStatus {
  enrolled: boolean
  engine: string
  threshold: number
  last_score: number
  last_reject: boolean
}

interface Props {
  send: (msg: object) => void
  fingerprintStatus: FingerprintStatus | null
}

const SAMPLE_RATE = 16000
const ENROLL_SEC  = 4

export function VoiceFingerprintPanel({ send, fingerprintStatus }: Props) {
  const [recording, setRecording] = useState(false)
  const [countdown, setCountdown] = useState(0)
  const [message, setMessage] = useState('')
  const mediaRef = useRef<MediaStream | null>(null)
  const chunksRef = useRef<Float32Array[]>([])
  const ctxRef = useRef<AudioContext | null>(null)

  const dim = (s = 9) => ({
    fontFamily: 'var(--font-mono)',
    fontSize: s,
    color: 'var(--text-dim)',
  })
  const label = { ...dim(9), letterSpacing: '0.2em', marginBottom: 4, display: 'block' as const }

  useEffect(() => {
    send({ type: 'voice_fingerprint_status', data: {} })
  }, [])

  async function startEnroll() {
    setMessage('')
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: { sampleRate: SAMPLE_RATE, channelCount: 1 } })
      mediaRef.current = stream
      ctxRef.current = new AudioContext({ sampleRate: SAMPLE_RATE })
      const src = ctxRef.current.createMediaStreamSource(stream)
      const proc = ctxRef.current.createScriptProcessor(4096, 1, 1)
      chunksRef.current = []

      proc.onaudioprocess = (e) => {
        chunksRef.current.push(new Float32Array(e.inputBuffer.getChannelData(0)))
      }
      src.connect(proc)
      proc.connect(ctxRef.current.destination)

      setRecording(true)
      setCountdown(ENROLL_SEC)
      const iv = setInterval(() => setCountdown(c => {
        if (c <= 1) clearInterval(iv)
        return c - 1
      }), 1000)

      setTimeout(() => {
        proc.disconnect()
        src.disconnect()
        stream.getTracks().forEach(t => t.stop())
        ctxRef.current?.close()
        setRecording(false)
        submitEnroll()
      }, ENROLL_SEC * 1000)
    } catch (e) {
      setMessage('Microphone access denied')
    }
  }

  function submitEnroll() {
    const all = chunksRef.current
    if (!all.length) { setMessage('No audio captured'); return }
    const total = all.reduce((s, c) => s + c.length, 0)
    const merged = new Float32Array(total)
    let offset = 0
    for (const c of all) { merged.set(c, offset); offset += c.length }

    // Convert float32 to int16 PCM
    const pcm = new Int16Array(merged.length)
    for (let i = 0; i < merged.length; i++) {
      pcm[i] = Math.max(-32768, Math.min(32767, merged[i] * 32768))
    }
    const b64 = btoa(String.fromCharCode(...new Uint8Array(pcm.buffer)))
    send({ type: 'voice_fingerprint_enroll', data: { audio_b64: b64 } })
    setMessage('Enrolling...')
  }

  function clear() {
    send({ type: 'voice_fingerprint_clear', data: {} })
    setMessage('Enrollment cleared')
  }

  function setThreshold(t: number) {
    send({ type: 'voice_fingerprint_threshold', data: { threshold: t } })
  }

  const enrolled = fingerprintStatus?.enrolled ?? false
  const score    = fingerprintStatus?.last_score ?? 1
  const rejected = fingerprintStatus?.last_reject ?? false
  const threshold = fingerprintStatus?.threshold ?? 0.72

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 12, padding: 12, overflowY: 'auto' }}>
      {/* Status */}
      <div style={{ padding: '10px', border: `1px solid ${enrolled ? 'var(--green)' : 'rgba(255,255,255,0.08)'}`, background: enrolled ? 'rgba(0,255,136,0.04)' : 'transparent' }}>
        <span style={label}>SPEAKER ENROLLMENT</span>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div style={{ width: 8, height: 8, borderRadius: '50%', background: enrolled ? 'var(--green)' : 'rgba(255,255,255,0.2)', boxShadow: enrolled ? '0 0 8px var(--green)' : 'none' }} />
          <span style={{ fontFamily: 'var(--font-hud)', fontSize: 12, color: enrolled ? 'var(--green)' : 'var(--text-dim)' }}>
            {enrolled ? `ENROLLED (${fingerprintStatus?.engine?.toUpperCase()})` : 'NOT ENROLLED'}
          </span>
        </div>
        {enrolled && (
          <div style={{ marginTop: 8, display: 'flex', gap: 16 }}>
            <div>
              <span style={dim(8)}>LAST SCORE</span>
              <div style={{ fontFamily: 'var(--font-mono)', fontSize: 13, color: rejected ? 'var(--red)' : 'var(--cyan)' }}>
                {score.toFixed(3)}
              </div>
            </div>
            <div>
              <span style={dim(8)}>STATUS</span>
              <div style={{ fontFamily: 'var(--font-hud)', fontSize: 11, color: rejected ? 'var(--red)' : 'var(--green)' }}>
                {rejected ? 'REJECTED' : 'VERIFIED'}
              </div>
            </div>
          </div>
        )}
      </div>

      {/* Enrollment */}
      <div style={{ padding: '10px', border: '1px solid rgba(255,255,255,0.08)' }}>
        <span style={label}>ENROLL VOICE</span>
        <div style={{ fontFamily: 'var(--font-hud)', fontSize: 10, color: 'var(--text-dim)', marginBottom: 10, lineHeight: 1.6 }}>
          Speak naturally for {ENROLL_SEC}s after clicking ENROLL. CORVUS will only respond to your voice after enrollment.
        </div>

        {recording && (
          <div style={{ padding: '8px 12px', border: '1px solid var(--red)', background: 'rgba(255,51,85,0.08)', marginBottom: 8, display: 'flex', alignItems: 'center', gap: 10 }}>
            <div style={{ width: 8, height: 8, borderRadius: '50%', background: 'var(--red)', animation: 'pulse 0.8s infinite' }} />
            <span style={{ fontFamily: 'var(--font-title)', fontSize: 11, letterSpacing: '0.2em', color: 'var(--red)' }}>
              RECORDING — {countdown}s
            </span>
          </div>
        )}

        <div style={{ display: 'flex', gap: 8 }}>
          <button className="hud-btn" onClick={startEnroll} disabled={recording}
            style={{ padding: '6px 16px', fontSize: 9, borderColor: 'var(--cyan)', color: 'var(--cyan)', letterSpacing: '0.2em', opacity: recording ? 0.5 : 1 }}>
            {recording ? 'RECORDING...' : '🎙 ENROLL'}
          </button>
          {enrolled && (
            <button className="hud-btn" onClick={clear}
              style={{ padding: '6px 16px', fontSize: 9, borderColor: 'var(--red)', color: 'var(--red)', letterSpacing: '0.2em' }}>
              CLEAR
            </button>
          )}
        </div>
        {message && <div style={{ ...dim(9), marginTop: 6, color: message.includes('error') || message.includes('denied') ? 'var(--red)' : 'var(--text-dim)' }}>{message}</div>}
      </div>

      {/* Threshold */}
      <div style={{ padding: '10px', border: '1px solid rgba(255,255,255,0.08)' }}>
        <span style={label}>SENSITIVITY THRESHOLD</span>
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <input
            type="range" min={0.4} max={0.95} step={0.01} value={threshold}
            onChange={e => setThreshold(parseFloat(e.target.value))}
            style={{ flex: 1 }}
          />
          <span style={{ fontFamily: 'var(--font-mono)', fontSize: 13, color: 'var(--cyan)', minWidth: 38 }}>
            {threshold.toFixed(2)}
          </span>
        </div>
        <div style={{ display: 'flex', justifyContent: 'space-between', marginTop: 4 }}>
          <span style={dim(8)}>PERMISSIVE (0.60)</span>
          <span style={dim(8)}>DEFAULT (0.72)</span>
          <span style={dim(8)}>STRICT (0.90)</span>
        </div>
        <div style={{ ...dim(9), marginTop: 6, color: 'var(--text-dim)', lineHeight: 1.5 }}>
          Higher = only accept audio very similar to your enrolled voice.
          Lower = reject obviously different voices only.
        </div>
      </div>

      {/* How it works */}
      <div style={{ padding: '10px', border: '1px solid rgba(255,255,255,0.06)', background: 'rgba(0,0,0,0.3)' }}>
        <span style={label}>HOW IT WORKS</span>
        <div style={{ ...dim(9), lineHeight: 1.7 }}>
          • Every voice command is compared against your enrolled speaker embedding<br />
          • If similarity &lt; threshold the transcript is silently discarded<br />
          • Prevents YouTube, TV, or other speakers from triggering CORVUS<br />
          • Uses resemblyzer GE2E → scipy MFCC → numpy energy (cascade fallback)<br />
          • Enrollment is stored locally in ~/Documents/CORVUS/voice_fingerprint.db
        </div>
      </div>
    </div>
  )
}
