import { useState } from 'react'
import type { WorkflowInfo, WorkflowResult } from '../../types/corvus'

interface Props {
  workflows: WorkflowInfo[]
  isRecording: boolean
  stepCount: number
  lastResult: WorkflowResult | null
  onStart: () => void
  onSave: (name: string, description: string) => void
  onCancel: () => void
  onReplay: (name: string) => void
  onDelete: (name: string) => void
  onRefresh: () => void
}

export function WorkflowPanel({
  workflows, isRecording, stepCount, lastResult,
  onStart, onSave, onCancel, onReplay, onDelete, onRefresh,
}: Props) {
  const [saveName, setSaveName] = useState('')
  const [saveDesc, setSaveDesc] = useState('')

  const dim = (size = 9) => ({ fontFamily: 'var(--font-mono)', fontSize: size, color: 'var(--text-dim)' })
  const hud = (size = 11) => ({ fontFamily: 'var(--font-hud)', fontSize: size, color: 'var(--text)' })

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 0, overflow: 'hidden' }}>

      {/* Header */}
      <div style={{ padding: '8px 12px', borderBottom: '1px solid rgba(255,255,255,0.06)', display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
        <span style={{ fontFamily: 'var(--font-title)', fontSize: 9, letterSpacing: '0.25em', color: 'var(--cyan)' }}>
          ⟳ WORKFLOW RECORDER
        </span>
        <button className="hud-btn" onClick={onRefresh} style={{ padding: '2px 8px', fontSize: 8 }}>↻</button>
      </div>

      <div style={{ flex: 1, overflowY: 'auto', padding: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>

        {/* Recording state */}
        {isRecording ? (
          <div style={{ padding: 14, border: '1px solid var(--red)', background: 'rgba(255,51,85,0.06)', textAlign: 'center' }}>
            <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', gap: 8, marginBottom: 10 }}>
              <div style={{ width: 8, height: 8, borderRadius: '50%', background: 'var(--red)', boxShadow: '0 0 10px var(--red)', animation: 'pulse 0.5s infinite' }} />
              <span style={{ fontFamily: 'var(--font-title)', fontSize: 10, letterSpacing: '0.2em', color: 'var(--red)' }}>
                RECORDING
              </span>
            </div>
            <div style={{ ...dim(10), marginBottom: 12 }}>
              {stepCount} step{stepCount !== 1 ? 's' : ''} captured
            </div>
            <input
              value={saveName}
              onChange={e => setSaveName(e.target.value)}
              placeholder="Workflow name..."
              style={{ width: '100%', marginBottom: 6, background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.1)', color: 'var(--text)', padding: '5px 8px', fontFamily: 'var(--font-hud)', fontSize: 11 }}
            />
            <input
              value={saveDesc}
              onChange={e => setSaveDesc(e.target.value)}
              placeholder="Description (optional)..."
              style={{ width: '100%', marginBottom: 10, background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.1)', color: 'var(--text)', padding: '5px 8px', fontFamily: 'var(--font-hud)', fontSize: 11 }}
            />
            <div style={{ display: 'flex', gap: 8 }}>
              <button className="hud-btn" onClick={() => { if (saveName) { onSave(saveName, saveDesc); setSaveName(''); setSaveDesc('') } }}
                disabled={!saveName}
                style={{ flex: 1, padding: '7px', fontSize: 9, borderColor: 'var(--green)', color: 'var(--green)' }}>
                ✓ SAVE
              </button>
              <button className="hud-btn danger" onClick={onCancel} style={{ padding: '7px 14px', fontSize: 9 }}>
                ✗ CANCEL
              </button>
            </div>
          </div>
        ) : (
          <button className="hud-btn" onClick={onStart}
            style={{ width: '100%', padding: '10px', fontSize: 10, borderColor: 'var(--red)', color: 'var(--red)', letterSpacing: '0.15em' }}>
            ⏺ START RECORDING
          </button>
        )}

        {/* Last result */}
        {lastResult && (
          <div style={{
            padding: '8px 10px',
            border: `1px solid ${lastResult.success ? 'rgba(0,255,136,0.3)' : 'rgba(255,51,85,0.3)'}`,
            background: lastResult.success ? 'rgba(0,255,136,0.04)' : 'rgba(255,51,85,0.04)',
          }}>
            <span style={{ ...dim(8), color: lastResult.success ? 'var(--green)' : 'var(--red)', letterSpacing: '0.15em', display: 'block', marginBottom: 4 }}>
              {lastResult.success ? '✓ COMPLETE' : '✗ PARTIAL'}
            </span>
            <span style={hud(10)}>{lastResult.workflow_name} — {lastResult.steps_run} steps</span>
          </div>
        )}

        {/* Saved workflows */}
        {workflows.length > 0 && (
          <div>
            <span style={{ ...dim(9), letterSpacing: '0.2em', display: 'block', marginBottom: 8 }}>
              SAVED WORKFLOWS ({workflows.length})
            </span>
            <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
              {workflows.map(w => (
                <div key={w.name} style={{
                  padding: '8px 10px',
                  border: '1px solid rgba(255,255,255,0.07)',
                  background: 'rgba(255,255,255,0.02)',
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 3 }}>
                    <span style={{ ...hud(11), flex: 1 }}>{w.name}</span>
                    <span style={dim(8)}>{w.step_count} steps</span>
                    <span style={dim(8)}>×{w.run_count}</span>
                  </div>
                  {w.description && (
                    <div style={{ ...dim(9), marginBottom: 5 }}>{w.description}</div>
                  )}
                  <div style={{ display: 'flex', gap: 6 }}>
                    <button className="hud-btn" onClick={() => onReplay(w.name)}
                      style={{ flex: 1, padding: '4px', fontSize: 8, borderColor: 'var(--cyan)', color: 'var(--cyan)' }}>
                      ▶ REPLAY
                    </button>
                    <button className="hud-btn danger" onClick={() => onDelete(w.name)}
                      style={{ padding: '4px 8px', fontSize: 8 }}>
                      DEL
                    </button>
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

        {workflows.length === 0 && !isRecording && (
          <div style={{ ...dim(), textAlign: 'center', padding: '20px 0', lineHeight: 1.8 }}>
            No workflows saved.<br />
            Record a sequence of commands,<br />
            then replay with one click.<br />
            <span style={{ color: 'var(--cyan)', fontSize: 8 }}>
              Voice: "CORVUS, record workflow"
            </span>
          </div>
        )}
      </div>
    </div>
  )
}
