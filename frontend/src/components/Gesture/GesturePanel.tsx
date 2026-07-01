import { useState } from 'react'
import { GestureStatus, GestureTrainingState } from '../../types/corvus'

interface Props {
  gestureStatus: GestureStatus | null
  trainingState: GestureTrainingState | null
  onTrainStart: (command: string, name: string) => void
  onTrainCancel: () => void
  onDelete: (command: string) => void
  onRefresh: () => void
}

export function GesturePanel({ gestureStatus, trainingState, onTrainStart, onTrainCancel, onDelete, onRefresh }: Props) {
  const [command, setCommand] = useState('')
  const [name, setName] = useState('')

  const dimText = (size = 9) => ({
    fontFamily: 'var(--font-mono)',
    fontSize: size,
    color: 'var(--text-dim)',
  })

  const isRecording = trainingState?.phase === 'recording'
  const isCountdown = trainingState?.phase === 'countdown'
  const isComplete = trainingState?.phase === 'complete'

  const progressPct = isRecording && trainingState.frames_needed
    ? ((trainingState.frames_captured ?? 0) / trainingState.frames_needed) * 100
    : 0

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 12, padding: 12, overflowY: 'auto' }}>
      {/* Header */}
      <div style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span style={{ fontFamily: 'var(--font-title)', fontSize: 10, letterSpacing: '0.25em', color: 'var(--cyan)' }}>
          ✋ GESTURE LIBRARY
        </span>
        {gestureStatus && (
          <span style={dimText()}>{gestureStatus.gesture_count} gestures learned</span>
        )}
      </div>

      {/* Training form */}
      {!trainingState || trainingState.phase === 'cancelled' || trainingState.phase === 'complete' ? (
        <div style={{ padding: '12px', border: '1px solid rgba(255,255,255,0.08)' }}>
          <span style={{ ...dimText(9), letterSpacing: '0.2em', display: 'block', marginBottom: 8 }}>TEACH NEW GESTURE</span>
          <input
            value={command}
            onChange={e => setCommand(e.target.value)}
            placeholder="Command (e.g. open terminal)"
            style={{ width: '100%', marginBottom: 6, background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.1)', color: 'var(--text)', padding: '5px 8px', fontFamily: 'var(--font-hud)', fontSize: 11 }}
          />
          <input
            value={name}
            onChange={e => setName(e.target.value)}
            placeholder="Name (e.g. two-finger point)"
            style={{ width: '100%', marginBottom: 8, background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.1)', color: 'var(--text)', padding: '5px 8px', fontFamily: 'var(--font-hud)', fontSize: 11 }}
          />
          <button
            className="hud-btn"
            onClick={() => { if (command) { onTrainStart(command, name); setCommand(''); setName('') } }}
            disabled={!command}
            style={{ width: '100%', padding: '8px', borderColor: 'var(--cyan)', color: 'var(--cyan)', fontSize: 10, letterSpacing: '0.15em' }}
          >
            ✋ START TRAINING
          </button>
          <div style={{ ...dimText(8), marginTop: 6, textAlign: 'center' }}>
            Or say: "CORVUS, learn this gesture"
          </div>
        </div>
      ) : (
        /* Training in progress */
        <div style={{
          padding: '16px', border: `1px solid ${isRecording ? 'var(--red)' : 'var(--orange)'}`,
          background: isRecording ? 'rgba(255,51,85,0.06)' : 'rgba(255,107,0,0.06)',
          textAlign: 'center',
        }}>
          {isCountdown && (
            <>
              <div style={{ fontFamily: 'var(--font-title)', fontSize: 10, letterSpacing: '0.2em', color: 'var(--orange)', marginBottom: 8 }}>
                GET READY
              </div>
              <div style={{ fontFamily: 'var(--font-mono)', fontSize: 32, color: 'var(--orange)' }}>
                {trainingState.count}
              </div>
              <div style={dimText()}>Hold your gesture when recording starts</div>
            </>
          )}

          {isRecording && (
            <>
              <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8, marginBottom: 10 }}>
                <div style={{
                  width: 8, height: 8, borderRadius: '50%', background: 'var(--red)',
                  boxShadow: '0 0 10px var(--red)', animation: 'pulse 0.5s infinite',
                }} />
                <span style={{ fontFamily: 'var(--font-title)', fontSize: 10, letterSpacing: '0.2em', color: 'var(--red)' }}>
                  RECORDING
                </span>
              </div>
              <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text-dim)', marginBottom: 8 }}>
                {trainingState.command?.toUpperCase()}
              </div>
              <div style={{ height: 4, background: 'rgba(255,255,255,0.08)', borderRadius: 2, marginBottom: 8 }}>
                <div style={{
                  height: '100%', width: `${progressPct}%`,
                  background: 'var(--red)', borderRadius: 2, transition: 'width 0.1s',
                }} />
              </div>
              <div style={dimText()}>
                {trainingState.frames_captured ?? 0} / {trainingState.frames_needed ?? 30} frames
              </div>
            </>
          )}

          {isComplete && (
            <>
              <div style={{ fontFamily: 'var(--font-title)', fontSize: 10, letterSpacing: '0.2em', color: 'var(--green)', marginBottom: 8 }}>
                ✓ GESTURE LEARNED
              </div>
              <div style={{ fontFamily: 'var(--font-hud)', fontSize: 13, color: 'var(--text)', marginBottom: 4 }}>
                {trainingState.name}
              </div>
              <div style={dimText()}>Sample #{trainingState.sample_count} recorded</div>
            </>
          )}

          {!isComplete && (
            <button className="hud-btn danger" onClick={onTrainCancel} style={{ marginTop: 12, padding: '5px 16px', fontSize: 9 }}>
              CANCEL
            </button>
          )}
        </div>
      )}

      {/* Gesture library */}
      {gestureStatus?.gestures && gestureStatus.gestures.length > 0 && (
        <div style={{ flex: 1, overflowY: 'auto' }}>
          <span style={{ ...dimText(9), letterSpacing: '0.2em', display: 'block', marginBottom: 8 }}>
            LEARNED GESTURES ({gestureStatus.gestures.length})
          </span>
          <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
            {gestureStatus.gestures.map(g => (
              <div key={g.command} style={{
                display: 'flex', alignItems: 'center', gap: 8,
                padding: '6px 10px',
                border: '1px solid rgba(255,255,255,0.06)',
                background: 'rgba(255,255,255,0.02)',
              }}>
                <div style={{ flex: 1 }}>
                  <div style={{ fontFamily: 'var(--font-hud)', fontSize: 11, color: 'var(--text)' }}>{g.name}</div>
                  <div style={{ fontFamily: 'var(--font-mono)', fontSize: 8, color: 'var(--cyan)' }}>
                    → {g.command.toUpperCase()}
                  </div>
                </div>
                <span style={dimText(8)}>{g.samples}x</span>
                <button className="hud-btn danger" onClick={() => onDelete(g.command)}
                  style={{ padding: '2px 8px', fontSize: 8 }}>
                  DEL
                </button>
                <button className="hud-btn" onClick={() => { setCommand(g.command); setName(g.name) }}
                  style={{ padding: '2px 8px', fontSize: 8, borderColor: 'var(--orange)', color: 'var(--orange)' }}>
                  +TRAIN
                </button>
              </div>
            ))}
          </div>
        </div>
      )}

      {gestureStatus && !gestureStatus.available && (
        <div style={{ ...dimText(), textAlign: 'center', padding: '20px 0', lineHeight: 1.8 }}>
          MediaPipe not installed.<br />
          <span style={{ color: 'var(--cyan)' }}>pip install mediapipe</span>
        </div>
      )}

      <button className="hud-btn" onClick={onRefresh} style={{ padding: '5px', fontSize: 9, marginTop: 'auto' }}>
        ↻ REFRESH
      </button>
    </div>
  )
}
