import { useState } from 'react'
import type { SecondBrainSearchResult, SecondBrainStatus } from '../../types/corvus'

interface Props {
  results: SecondBrainSearchResult[]
  synthesis: string
  query: string
  status: SecondBrainStatus | null
  onSearch: (query: string) => void
  onRefreshStatus: () => void
}

const SOURCE_COLORS: Record<string, string> = {
  memory: 'var(--cyan)',
  obsidian: '#9f7dff',
  code: '#00FF88',
  terminal: '#FF6B00',
  design: '#c9a84c',
  temporal: 'var(--text-dim)',
}

const SOURCE_ICONS: Record<string, string> = {
  memory: '◐',
  obsidian: '◈',
  code: '{}',
  terminal: '$',
  design: '✦',
  temporal: '⏱',
}

const QUICK_QUERIES = [
  'auth bug', 'what was I working on', 'recent commits',
  'chord progressions', 'trading strategy', 'design decisions',
]

export function SecondBrainPanel({ results, synthesis, query, status, onSearch, onRefreshStatus }: Props) {
  const [input, setInput] = useState('')

  const dim = (size = 9) => ({
    fontFamily: 'var(--font-mono)',
    fontSize: size,
    color: 'var(--text-dim)',
  })

  const handleSearch = () => {
    const q = input.trim()
    if (!q) return
    onSearch(q)
  }

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 0, overflow: 'hidden' }}>

      {/* Header */}
      <div style={{ padding: '8px 12px', borderBottom: '1px solid rgba(255,255,255,0.06)', display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
        <span style={{ fontFamily: 'var(--font-title)', fontSize: 9, letterSpacing: '0.25em', color: 'var(--cyan)' }}>
          ◐ SECOND BRAIN
        </span>
        <button className="hud-btn" onClick={onRefreshStatus} style={{ padding: '2px 8px', fontSize: 8 }}>↻</button>
      </div>

      {/* Source indicators */}
      {status && (
        <div style={{ padding: '6px 12px', display: 'flex', gap: 10, borderBottom: '1px solid rgba(255,255,255,0.04)' }}>
          {[
            { key: 'memory', label: 'MEM', connected: status.memory_connected },
            { key: 'obsidian', label: 'OBS', connected: status.vault_connected },
            { key: 'code', label: 'CODE', connected: status.workspace_connected },
            { key: 'terminal', label: `TERM ${status.terminal_entries}`, connected: true },
          ].map(s => (
            <span key={s.key} style={{
              fontFamily: 'var(--font-mono)', fontSize: 8,
              color: s.connected ? SOURCE_COLORS[s.key] : 'var(--text-dim)',
              opacity: s.connected ? 1 : 0.4,
            }}>
              {SOURCE_ICONS[s.key]} {s.label}
            </span>
          ))}
        </div>
      )}

      {/* Search */}
      <div style={{ padding: '10px 12px', borderBottom: '1px solid rgba(255,255,255,0.06)' }}>
        <div style={{ display: 'flex', gap: 6, marginBottom: 8 }}>
          <input
            value={input}
            onChange={e => setInput(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && handleSearch()}
            placeholder="Search everything you know..."
            style={{
              flex: 1, background: 'rgba(255,255,255,0.04)',
              border: '1px solid rgba(255,255,255,0.12)', color: 'var(--text)',
              padding: '6px 10px', fontFamily: 'var(--font-hud)', fontSize: 11,
            }}
          />
          <button className="hud-btn" onClick={handleSearch}
            style={{ padding: '6px 12px', fontSize: 10, borderColor: 'var(--cyan)', color: 'var(--cyan)' }}>
            ⊕
          </button>
        </div>
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
          {QUICK_QUERIES.map(q => (
            <button key={q} className="hud-btn" onClick={() => { setInput(q); onSearch(q) }}
              style={{ padding: '2px 7px', fontSize: 8, letterSpacing: '0.06em' }}>
              {q}
            </button>
          ))}
        </div>
      </div>

      {/* Synthesis */}
      {synthesis && (
        <div style={{ padding: '10px 12px', background: 'rgba(0,212,255,0.04)', borderBottom: '1px solid rgba(0,212,255,0.1)' }}>
          <span style={{ ...dim(8), letterSpacing: '0.2em', display: 'block', marginBottom: 5, color: 'var(--cyan)' }}>
            SYNTHESIS — {query?.toUpperCase()}
          </span>
          <div style={{ fontFamily: 'var(--font-hud)', fontSize: 12, color: 'var(--text)', lineHeight: 1.6 }}>
            {synthesis}
          </div>
        </div>
      )}

      {/* Results */}
      <div style={{ flex: 1, overflowY: 'auto', padding: '8px 12px' }}>
        {results.length > 0 && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            {results.map((r, i) => (
              <div key={i} style={{
                padding: '7px 10px',
                border: `1px solid rgba(255,255,255,0.05)`,
                borderLeft: `2px solid ${SOURCE_COLORS[r.source] || 'var(--border)'}`,
                background: 'rgba(255,255,255,0.015)',
              }}>
                <div style={{ display: 'flex', alignItems: 'center', gap: 6, marginBottom: 3 }}>
                  <span style={{ fontFamily: 'var(--font-mono)', fontSize: 8, color: SOURCE_COLORS[r.source] || 'var(--cyan)' }}>
                    {SOURCE_ICONS[r.source]} {r.source.toUpperCase()}
                  </span>
                  <span style={{ fontFamily: 'var(--font-title)', fontSize: 9, color: 'var(--text)', flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                    {r.title}
                  </span>
                  <span style={{ ...dim(7) }}>{Math.round(r.score * 100)}%</span>
                </div>
                <div style={{ fontFamily: 'var(--font-hud)', fontSize: 10, color: 'var(--text-mid)', lineHeight: 1.5 }}>
                  {r.content}
                </div>
                {r.timestamp && (
                  <div style={{ ...dim(8), marginTop: 3 }}>{r.timestamp.slice(0, 16)}</div>
                )}
              </div>
            ))}
          </div>
        )}
        {results.length === 0 && !synthesis && (
          <div style={{ ...dim(), textAlign: 'center', padding: '30px 0', lineHeight: 2 }}>
            Searches: memory · Obsidian · code · terminal<br />
            Say "find [topic]" or type above.<br />
            <span style={{ color: 'var(--cyan)', fontSize: 8 }}>
              Voice: "CORVUS, find where I worked on..."
            </span>
          </div>
        )}
      </div>
    </div>
  )
}
