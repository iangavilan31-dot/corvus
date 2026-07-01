import { useState, useEffect } from 'react'
import type { CortexThought, CortexStats } from '../../types/corvus'

interface Props {
  thought: CortexThought | null
  stats: CortexStats | null
  onThink: (query: string) => void
  onObserve: (text: string) => void
  onRefreshStats: () => void
  onSave: () => void
}

const QUICK_PROBES = [
  'debugging', 'trading', 'music', 'design', 'meeting',
  'obsidian', 'coffee', 'tired', 'focus', 'git commit',
]

export function CortexPanel({ thought, stats, onThink, onObserve, onRefreshStats, onSave }: Props) {
  const [query, setQuery] = useState('')
  const [activeTab, setActiveTab] = useState<'think' | 'stats' | 'assemblies'>('think')
  const [pulseIds, setPulseIds] = useState<Set<string>>(new Set())

  // Pulse newly arrived associations
  useEffect(() => {
    if (!thought?.associations.length) return
    const ids = new Set(thought.associations)
    setPulseIds(ids)
    const t = setTimeout(() => setPulseIds(new Set()), 1800)
    return () => clearTimeout(t)
  }, [thought])

  const dim = (size = 9) => ({
    fontFamily: 'var(--font-mono)', fontSize: size, color: 'var(--text-dim)',
  })
  const hud = (size = 11) => ({
    fontFamily: 'var(--font-hud)', fontSize: size, color: 'var(--text)',
  })
  const cyan = (size = 9) => ({
    fontFamily: 'var(--font-mono)', fontSize: size, color: 'var(--cyan)',
  })

  const confidenceColor = (c: number) =>
    c > 0.6 ? 'var(--green)' : c > 0.3 ? 'var(--orange)' : 'var(--text-dim)'

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', overflow: 'hidden' }}>

      {/* Header */}
      <div style={{
        padding: '8px 12px',
        borderBottom: '1px solid rgba(255,255,255,0.06)',
        display: 'flex',
        alignItems: 'center',
        justifyContent: 'space-between',
      }}>
        <span style={{ fontFamily: 'var(--font-title)', fontSize: 9, letterSpacing: '0.25em', color: 'var(--cyan)' }}>
          ◈ NEURAL CORTEX — STDP
        </span>
        <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          {stats && (
            <span style={{ ...dim(8), color: 'var(--text-dim)' }}>
              {stats.neurons}N · {stats.synapses}S · Σ{stats.step}
            </span>
          )}
          <button className="hud-btn" onClick={onRefreshStats} style={{ padding: '2px 8px', fontSize: 8 }}>↻</button>
          <button className="hud-btn" onClick={onSave} style={{ padding: '2px 8px', fontSize: 8 }}>⬇ SAVE</button>
        </div>
      </div>

      {/* Tabs */}
      <div style={{ display: 'flex', borderBottom: '1px solid rgba(255,255,255,0.06)' }}>
        {(['think', 'stats', 'assemblies'] as const).map(tab => (
          <button key={tab} onClick={() => setActiveTab(tab)} style={{
            flex: 1,
            background: activeTab === tab ? 'rgba(0,212,255,0.06)' : 'transparent',
            border: 'none',
            borderBottom: `2px solid ${activeTab === tab ? 'var(--cyan)' : 'transparent'}`,
            color: activeTab === tab ? 'var(--cyan)' : 'var(--text-dim)',
            fontFamily: 'var(--font-title)',
            fontSize: 8, letterSpacing: '0.1em',
            padding: '6px 4px',
            cursor: 'pointer',
          }}>
            {tab === 'think' ? '⊕ THINK' : tab === 'stats' ? '◈ NETWORK' : '◉ ASSEMBLIES'}
          </button>
        ))}
      </div>

      <div style={{ flex: 1, overflowY: 'auto', padding: 12, display: 'flex', flexDirection: 'column', gap: 10 }}>

        {/* ── THINK tab ─────────────────────────────────────────────────── */}
        {activeTab === 'think' && (
          <>
            {/* Query input */}
            <div style={{ display: 'flex', gap: 6 }}>
              <input
                value={query}
                onChange={e => setQuery(e.target.value)}
                onKeyDown={e => e.key === 'Enter' && query.trim() && (onThink(query), setQuery(''))}
                placeholder="Probe the network..."
                style={{
                  flex: 1,
                  background: 'rgba(255,255,255,0.04)',
                  border: '1px solid rgba(0,212,255,0.2)',
                  color: 'var(--text)',
                  padding: '6px 10px',
                  fontFamily: 'var(--font-hud)',
                  fontSize: 11,
                }}
              />
              <button className="hud-btn" onClick={() => { if (query.trim()) { onThink(query); setQuery('') } }}
                style={{ padding: '6px 12px', fontSize: 9, borderColor: 'var(--cyan)', color: 'var(--cyan)' }}>
                ⊕
              </button>
            </div>

            {/* Quick probes */}
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
              {QUICK_PROBES.map(p => (
                <button key={p} className="hud-btn" onClick={() => onThink(p)}
                  style={{ padding: '2px 7px', fontSize: 8 }}>
                  {p}
                </button>
              ))}
            </div>

            {/* Thought result */}
            {thought && (
              <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
                {/* Header */}
                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between' }}>
                  <span style={{ ...cyan(8), letterSpacing: '0.15em' }}>
                    PATTERN COMPLETION
                  </span>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 6 }}>
                    <div style={{
                      width: Math.round(thought.confidence * 60),
                      height: 3,
                      background: confidenceColor(thought.confidence),
                      boxShadow: `0 0 6px ${confidenceColor(thought.confidence)}`,
                    }} />
                    <span style={{ ...dim(8), color: confidenceColor(thought.confidence) }}>
                      {Math.round(thought.confidence * 100)}%
                    </span>
                  </div>
                </div>

                {/* Seed concepts */}
                {thought.seed_concepts.length > 0 && (
                  <div>
                    <div style={{ ...dim(8), marginBottom: 4, letterSpacing: '0.1em' }}>SEED CONCEPTS</div>
                    <div style={{ display: 'flex', flexWrap: 'wrap', gap: 3 }}>
                      {thought.seed_concepts.map(c => (
                        <span key={c} style={{
                          padding: '2px 7px',
                          background: 'rgba(0,212,255,0.1)',
                          border: '1px solid rgba(0,212,255,0.3)',
                          ...hud(9),
                          color: 'var(--cyan)',
                        }}>
                          {c}
                        </span>
                      ))}
                    </div>
                  </div>
                )}

                {/* Associations */}
                {thought.associations.length > 0 && (
                  <div>
                    <div style={{ ...dim(8), marginBottom: 6, letterSpacing: '0.1em' }}>
                      STDP-LEARNED ASSOCIATIONS
                    </div>
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 4 }}>
                      {thought.associations.map((a, i) => (
                        <div key={a} style={{
                          display: 'flex',
                          alignItems: 'center',
                          gap: 8,
                          padding: '4px 8px',
                          background: pulseIds.has(a) ? 'rgba(0,255,136,0.08)' : 'rgba(255,255,255,0.02)',
                          border: `1px solid ${pulseIds.has(a) ? 'rgba(0,255,136,0.3)' : 'rgba(255,255,255,0.06)'}`,
                          transition: 'all 0.4s ease',
                        }}>
                          <span style={{
                            fontFamily: 'var(--font-mono)',
                            fontSize: 8,
                            color: 'var(--text-dim)',
                            width: 16,
                            textAlign: 'right',
                          }}>
                            {i + 1}
                          </span>
                          {/* Synaptic strength bar */}
                          <div style={{
                            width: Math.round((1 - i / thought.associations.length) * 40),
                            height: 2,
                            background: 'var(--cyan)',
                            opacity: 0.6,
                          }} />
                          <span style={{ ...hud(10), flex: 1 }}>{a}</span>
                          <button className="hud-btn" onClick={() => onThink(a)}
                            style={{ padding: '1px 5px', fontSize: 7, opacity: 0.5 }}>
                            →
                          </button>
                        </div>
                      ))}
                    </div>
                  </div>
                )}

                {/* Active assemblies */}
                {thought.assemblies.length > 0 && (
                  <div>
                    <div style={{ ...dim(8), marginBottom: 4, letterSpacing: '0.1em' }}>
                      RECOGNIZED ASSEMBLIES
                    </div>
                    {thought.assemblies.map(a => (
                      <div key={a} style={{
                        padding: '4px 8px',
                        border: '1px solid rgba(255,107,0,0.3)',
                        background: 'rgba(255,107,0,0.05)',
                        ...hud(9),
                        color: 'var(--orange)',
                        marginBottom: 4,
                      }}>
                        ◉ {a}
                      </div>
                    ))}
                  </div>
                )}

                {/* Recently active */}
                {thought.active_labels.length > 0 && (
                  <div>
                    <div style={{ ...dim(8), marginBottom: 4, letterSpacing: '0.1em' }}>RECENTLY ACTIVE</div>
                    <div style={{ ...dim(9), lineHeight: 1.8 }}>
                      {thought.active_labels.join(' · ')}
                    </div>
                  </div>
                )}

                {thought.associations.length === 0 && (
                  <div style={{ ...dim(9), textAlign: 'center', padding: '16px 0', lineHeight: 1.8 }}>
                    No associations yet.<br />
                    Network needs more events to learn from.<br />
                    <span style={{ color: 'var(--cyan)', fontSize: 8 }}>
                      Associations form as CORVUS observes patterns.
                    </span>
                  </div>
                )}
              </div>
            )}

            {!thought && (
              <div style={{ ...dim(9), textAlign: 'center', padding: '24px 0', lineHeight: 2 }}>
                Enter a concept above to probe<br />
                the learned association network.<br />
                <span style={{ color: 'var(--cyan)', fontSize: 8 }}>
                  STDP: associations form from temporal co-occurrence.
                </span>
              </div>
            )}
          </>
        )}

        {/* ── NETWORK tab ───────────────────────────────────────────────── */}
        {activeTab === 'stats' && stats && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            {/* Core metrics */}
            <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 6 }}>
              {[
                { label: 'NEURONS', value: stats.neurons },
                { label: 'SYNAPSES', value: stats.synapses },
                { label: 'ASSEMBLIES', value: stats.assemblies },
                { label: 'NET STEPS', value: stats.step },
                { label: 'CORTEX STEPS', value: stats.cortex_steps },
                { label: 'AVG WEIGHT', value: stats.avg_weight.toFixed(4) },
                { label: 'RECENT ACTIVE', value: stats.active_recently },
              ].map(m => (
                <div key={m.label} style={{
                  padding: '6px 8px',
                  border: '1px solid rgba(255,255,255,0.06)',
                  background: 'rgba(255,255,255,0.02)',
                }}>
                  <div style={{ ...dim(7), marginBottom: 3, letterSpacing: '0.12em' }}>{m.label}</div>
                  <div style={{ fontFamily: 'var(--font-hud)', fontSize: 14, color: 'var(--cyan)' }}>
                    {m.value}
                  </div>
                </div>
              ))}
            </div>

            {/* Top neurons */}
            {stats.top_neurons.length > 0 && (
              <div>
                <div style={{ ...dim(8), marginBottom: 6, letterSpacing: '0.15em' }}>TOP NEURONS BY ACTIVITY</div>
                {stats.top_neurons.map((n, i) => (
                  <div key={n.label} style={{
                    display: 'flex', alignItems: 'center', gap: 8,
                    padding: '4px 6px', marginBottom: 3,
                    borderLeft: `2px solid rgba(0,212,255,${0.8 - i * 0.12})`,
                  }}>
                    <span style={{ ...dim(8), width: 20 }}>#{i + 1}</span>
                    <div style={{
                      width: Math.min(80, n.fires * 0.5),
                      height: 2,
                      background: 'var(--cyan)',
                      opacity: 0.5,
                    }} />
                    <span style={{ ...hud(10), flex: 1 }}>{n.label}</span>
                    <span style={{ ...dim(8) }}>{n.fires}×</span>
                  </div>
                ))}
              </div>
            )}

            {/* Last associations */}
            {stats.last_associations.length > 0 && (
              <div>
                <div style={{ ...dim(8), marginBottom: 4 }}>LAST ASSOCIATIONS</div>
                <div style={{ ...dim(9), lineHeight: 1.8, color: 'var(--text)' }}>
                  {stats.last_associations.join(' · ')}
                </div>
              </div>
            )}
          </div>
        )}

        {activeTab === 'stats' && !stats && (
          <div style={{ ...dim(9), textAlign: 'center', padding: '20px 0' }}>
            Press ↻ to load network stats
          </div>
        )}

        {/* ── ASSEMBLIES tab ────────────────────────────────────────────── */}
        {activeTab === 'assemblies' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
            <div style={{ ...dim(8), letterSpacing: '0.12em', marginBottom: 4 }}>
              LEARNED CONCEPT ASSEMBLIES
            </div>
            <div style={{ ...dim(9), lineHeight: 1.7, marginBottom: 8 }}>
              Assemblies are clusters of neurons with strong mutual connections —
              they represent recurring experiential patterns in your workflow.
            </div>
            {stats?.assembly_names.length ? (
              stats.assembly_names.map((name, i) => (
                <div key={name} style={{
                  padding: '7px 10px',
                  border: '1px solid rgba(255,107,0,0.2)',
                  background: 'rgba(255,107,0,0.03)',
                }}>
                  <div style={{
                    fontFamily: 'var(--font-mono)',
                    fontSize: 8,
                    color: 'var(--text-dim)',
                    marginBottom: 3,
                  }}>
                    ASSEMBLY #{i + 1}
                  </div>
                  <div style={{ ...hud(10), color: 'var(--orange)' }}>
                    {name}
                  </div>
                  <button className="hud-btn" onClick={() => onThink(name.split(' · ')[0])}
                    style={{ marginTop: 6, padding: '2px 8px', fontSize: 8 }}>
                    PROBE →
                  </button>
                </div>
              ))
            ) : (
              <div style={{ ...dim(9), textAlign: 'center', padding: '20px 0', lineHeight: 1.8 }}>
                No assemblies formed yet.<br />
                Assemblies emerge after neurons co-activate<br />
                repeatedly — typically after a few hours of use.<br />
                <span style={{ color: 'var(--cyan)', fontSize: 8 }}>
                  Min 3 neurons with weight &gt;0.42 between all pairs.
                </span>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
