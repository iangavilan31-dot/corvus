import { useState } from 'react'
import { MeetingStateData } from '../../types/corvus'

interface Props {
  meetingState: MeetingStateData | null
  onStart: (title?: string) => void
  onStop: () => void
}

export function MeetingPanel({ meetingState, onStart, onStop }: Props) {
  const [title, setTitle] = useState('')
  const active = meetingState?.active ?? false

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 10 }}>
      <div style={{
        fontFamily: 'var(--font-title)', fontSize: 9,
        letterSpacing: '0.15em', color: active ? 'var(--green)' : 'var(--text-dim)',
        display: 'flex', alignItems: 'center', gap: 6,
      }}>
        {active && (
          <div style={{
            width: 6, height: 6, borderRadius: '50%',
            background: 'var(--red)',
            boxShadow: '0 0 8px var(--red)',
            animation: 'pulse 1s ease-in-out infinite',
          }} />
        )}
        {active ? `◉ RECORDING — ${meetingState?.title}` : '◎ MEETING ASSISTANT'}
      </div>

      {!active ? (
        <>
          <div style={{
            fontFamily: 'var(--font-mono)', fontSize: 9,
            color: 'var(--text-dim)', lineHeight: 1.6,
          }}>
            Records system audio (meetings, calls, videos) and generates real-time
            transcripts + summaries in your Obsidian vault. Fully local — no cloud required.
          </div>
          <input
            style={{
              background: 'rgba(0,18,30,0.8)',
              border: '1px solid var(--border)', color: 'var(--text)',
              fontFamily: 'var(--font-mono)', fontSize: 10,
              padding: '6px 8px', outline: 'none',
            }}
            placeholder="Meeting title (optional)"
            value={title}
            onChange={e => setTitle(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && onStart(title)}
          />
          <button
            className="hud-btn"
            style={{ fontSize: 10, padding: '10px', borderColor: 'var(--red)', color: 'var(--red)' }}
            onClick={() => onStart(title)}
          >
            ● START RECORDING
          </button>
          <div style={{
            fontFamily: 'var(--font-mono)', fontSize: 9, color: 'var(--text-dim)',
            marginTop: 4, lineHeight: 1.6,
          }}>
            <div style={{ color: 'var(--cyan)', marginBottom: 4 }}>WHAT IT CAPTURES</div>
            <div>• All system audio (Zoom, Teams, Google Meet)</div>
            <div>• Live transcription every 10 seconds</div>
            <div>• AI summaries every 2 minutes</div>
            <div>• Action items + decisions extracted</div>
            <div>• Full notes saved to Obsidian</div>
          </div>
        </>
      ) : (
        <>
          <div style={{
            fontFamily: 'var(--font-mono)', fontSize: 9,
            color: 'var(--text-dim)', lineHeight: 1.7,
          }}>
            <div>Recording in progress...</div>
            <div style={{ marginTop: 4 }}>
              Notes: <span style={{ color: 'var(--cyan)', wordBreak: 'break-all' }}>
                {meetingState?.obsidian_path ?? 'saving...'}
              </span>
            </div>
          </div>
          <button
            className="hud-btn danger"
            style={{ fontSize: 10, padding: '10px', marginTop: 'auto' }}
            onClick={onStop}
          >
            ⏹ STOP RECORDING
          </button>
        </>
      )}
    </div>
  )
}
