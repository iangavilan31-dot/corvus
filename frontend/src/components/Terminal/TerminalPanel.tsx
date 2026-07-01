import { useState, useRef, useEffect, KeyboardEvent } from 'react'
import { TerminalResult } from '../../types/corvus'

interface Props {
  history: TerminalResult[]
  lastResult: TerminalResult | null
  onRun: (cmd: string, confirmed?: boolean) => void
  onCancel: () => void
}

export function TerminalPanel({ history, lastResult, onRun, onCancel }: Props) {
  const [input, setInput] = useState('')
  const [histIdx, setHistIdx] = useState(-1)
  const bottomRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' })
  }, [history])

  const handleKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && input.trim()) {
      onRun(input.trim())
      setInput('')
      setHistIdx(-1)
    } else if (e.key === 'ArrowUp') {
      const cmds = history.map(h => h.command)
      const next = Math.min(histIdx + 1, cmds.length - 1)
      setHistIdx(next)
      setInput(cmds[cmds.length - 1 - next] ?? '')
    } else if (e.key === 'ArrowDown') {
      const next = Math.max(histIdx - 1, -1)
      setHistIdx(next)
      setInput(next === -1 ? '' : history[history.length - 1 - next]?.command ?? '')
    }
  }

  const needsConfirm = lastResult?.requires_confirm && !lastResult.success

  return (
    <div style={{
      height: '100%', display: 'flex', flexDirection: 'column',
      fontFamily: 'var(--font-mono)', fontSize: 10,
    }}>
      {/* Output area */}
      <div style={{
        flex: 1, overflowY: 'auto', padding: '4px 0',
        display: 'flex', flexDirection: 'column', gap: 6,
      }}>
        {history.length === 0 && (
          <div style={{ color: 'var(--text-dim)', fontSize: 9 }}>
            Type a command or say it to CORVUS — git, npm, python, etc.
          </div>
        )}
        {history.map((r, i) => (
          <div key={i} style={{ borderBottom: '1px solid rgba(0,212,255,0.06)', paddingBottom: 4 }}>
            <div style={{ color: 'var(--cyan)', marginBottom: 2 }}>
              <span style={{ color: 'var(--text-dim)', marginRight: 6 }}>$</span>
              {r.command}
              <span style={{
                marginLeft: 8, fontSize: 8,
                color: r.success ? 'var(--green)' : 'var(--red)',
              }}>
                {r.success ? `✓ ${r.duration}s` : `✗ exit ${r.returncode}`}
              </span>
            </div>
            {r.stdout && (
              <pre style={{
                margin: 0, color: 'var(--text)', whiteSpace: 'pre-wrap',
                wordBreak: 'break-all', fontSize: 9, lineHeight: 1.4,
              }}>
                {r.stdout.slice(0, 2000)}
              </pre>
            )}
            {r.stderr && (
              <pre style={{
                margin: 0, color: 'var(--red)', whiteSpace: 'pre-wrap',
                wordBreak: 'break-all', fontSize: 9, lineHeight: 1.4,
              }}>
                {r.stderr.slice(0, 500)}
              </pre>
            )}
          </div>
        ))}
        <div ref={bottomRef} />
      </div>

      {/* Confirmation prompt */}
      {needsConfirm && (
        <div style={{
          padding: '6px 8px', background: 'rgba(255,51,85,0.1)',
          border: '1px solid var(--red)', marginBottom: 4,
        }}>
          <div style={{ color: 'var(--red)', fontSize: 9, marginBottom: 4 }}>
            ⚠ {lastResult?.requires_confirm}
          </div>
          <div style={{ display: 'flex', gap: 6 }}>
            <button
              className="hud-btn"
              style={{ fontSize: 8, padding: '3px 10px', borderColor: 'var(--red)', color: 'var(--red)' }}
              onClick={() => lastResult && onRun(lastResult.command, true)}
            >
              CONFIRM
            </button>
            <button
              className="hud-btn"
              style={{ fontSize: 8, padding: '3px 10px' }}
              onClick={onCancel}
            >
              CANCEL
            </button>
          </div>
        </div>
      )}

      {/* Input */}
      <div style={{ display: 'flex', alignItems: 'center', gap: 6, paddingTop: 4, borderTop: '1px solid var(--border)' }}>
        <span style={{ color: 'var(--cyan)', fontSize: 10 }}>$</span>
        <input
          style={{
            flex: 1, background: 'transparent', border: 'none',
            color: 'var(--text)', fontFamily: 'var(--font-mono)',
            fontSize: 10, outline: 'none',
          }}
          placeholder="enter command..."
          value={input}
          onChange={e => setInput(e.target.value)}
          onKeyDown={handleKey}
          spellCheck={false}
          autoComplete="off"
        />
      </div>
    </div>
  )
}
