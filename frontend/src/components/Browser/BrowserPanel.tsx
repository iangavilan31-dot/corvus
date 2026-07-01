import { useState, KeyboardEvent } from 'react'
import { BrowserActionResult } from '../../types/corvus'

interface Props {
  action: BrowserActionResult | null
  onExecute: (intent: string) => void
  onClose: () => void
}

export function BrowserPanel({ action, onExecute, onClose }: Props) {
  const [input, setInput] = useState('')

  const handle = () => {
    if (input.trim()) {
      onExecute(input.trim())
      setInput('')
    }
  }

  const handleKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter') handle()
  }

  const QUICK_CMDS = [
    'go to google.com',
    'scroll down',
    'go back',
    'screenshot',
  ]

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 8 }}>
      <div style={{
        fontFamily: 'var(--font-mono)', fontSize: 9,
        color: 'var(--text-dim)', textTransform: 'uppercase', letterSpacing: '0.15em',
      }}>
        Browser Pilot {!action ? '· IDLE' : `· ${action.url.slice(0, 40)}`}
      </div>

      {/* Quick commands */}
      <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap' }}>
        {QUICK_CMDS.map(cmd => (
          <button
            key={cmd}
            className="hud-btn"
            style={{ fontSize: 8, padding: '2px 8px' }}
            onClick={() => onExecute(cmd)}
          >
            {cmd}
          </button>
        ))}
        <button className="hud-btn danger" style={{ fontSize: 8, padding: '2px 8px' }} onClick={onClose}>
          CLOSE
        </button>
      </div>

      {/* Input */}
      <div style={{ display: 'flex', gap: 4 }}>
        <input
          style={{
            flex: 1, background: 'rgba(0,18,30,0.8)',
            border: '1px solid var(--border)', color: 'var(--text)',
            fontFamily: 'var(--font-mono)', fontSize: 10, padding: '5px 8px', outline: 'none',
          }}
          placeholder='Say "go to...", "click...", "search..."'
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={handleKey}
        />
        <button className="hud-btn" style={{ fontSize: 9, padding: '5px 12px' }} onClick={handle}>
          GO
        </button>
      </div>

      {/* Last action */}
      {action && (
        <div style={{
          flex: 1, overflow: 'auto',
          fontFamily: 'var(--font-mono)', fontSize: 9,
        }}>
          <div style={{
            color: action.success ? 'var(--green)' : 'var(--red)',
            marginBottom: 4,
          }}>
            {action.success ? '✓' : '✗'} {action.action_taken}
          </div>
          {action.error && (
            <div style={{ color: 'var(--red)', marginBottom: 4 }}>{action.error}</div>
          )}
          {action.screenshot_b64 && (
            <img
              src={`data:image/jpeg;base64,${action.screenshot_b64}`}
              style={{ width: '100%', border: '1px solid var(--border)', display: 'block' }}
              alt="browser screenshot"
            />
          )}
        </div>
      )}

      {!action && (
        <div style={{ color: 'var(--text-dim)', fontFamily: 'var(--font-mono)', fontSize: 9 }}>
          Control your browser with natural language.
          <br />Try: "search for React tutorials", "go to github.com"
        </div>
      )}
    </div>
  )
}
