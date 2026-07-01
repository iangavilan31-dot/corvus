import { useState } from 'react'

interface TasteNodeDisplay {
  label: string
  weight: number
  reinforcement_count: number
  category: string
}

interface ProfileInfo {
  name: string
  description: string
  custom: boolean
  active: boolean
}

interface DesignStats {
  node_count: number
  strong_likes: string[]
  strong_rejections: string[]
  explicit_rules: string[]
  explicit_rejections: string[]
  active_profile: string | null
  profiles: ProfileInfo[]
  vision_boards: number
  trends: Array<{ category: string; direction: string; delta: number }>
  last_updated: string
}

interface DesignResult {
  source: string
  result?: string
  intent?: string
  parameters?: Record<string, unknown>
}

interface Props {
  stats: DesignStats | null
  lastResult: DesignResult | null
  onSetProfile: (profile: string) => void
  onIngestScreenshot: () => void
  onApplyIntent: (intent: string) => void
  onCritique: () => void
  onExplain: () => void
  onAddRule: (rule: string) => void
  onRefresh: () => void
}

const BUILT_IN_PROFILES = [
  { id: 'CORVUS_CORE', label: 'CORVUS CORE', color: 'var(--cyan)', desc: 'Iron Man HUD' },
  { id: 'CINEMATIC_MINIMAL', label: 'CINEMATIC', color: '#c9a84c', desc: 'Film editorial' },
  { id: 'TACTICAL_GLASS', label: 'TACTICAL', color: '#FF8C00', desc: 'Military glass' },
  { id: 'INDUSTRIAL_HUD', label: 'INDUSTRIAL', color: 'var(--red)', desc: 'Heavy brutalist' },
  { id: 'SCHOLAR_DARK', label: 'SCHOLAR', color: '#d4af37', desc: 'Academic dark' },
  { id: 'NEURAL_LUXURY', label: 'NEURAL LUX', color: '#9f7dff', desc: 'Indigo luxury' },
]

const INTENT_PRESETS = [
  'iron man hud', 'premium', 'cinematic', 'minimal',
  'cybernetic', 'luxury', 'tactical', 'academic',
]

export function DesignIntelligencePanel({
  stats, lastResult, onSetProfile, onIngestScreenshot,
  onApplyIntent, onCritique, onExplain, onAddRule, onRefresh,
}: Props) {
  const [tab, setTab] = useState<'profiles' | 'taste' | 'rules' | 'vision'>('profiles')
  const [ruleInput, setRuleInput] = useState('')
  const [intentInput, setIntentInput] = useState('')

  const dim = (size = 9) => ({
    fontFamily: 'var(--font-mono)',
    fontSize: size,
    color: 'var(--text-dim)',
  })

  const hud = (size = 11) => ({
    fontFamily: 'var(--font-hud)',
    fontSize: size,
    color: 'var(--text)',
  })

  const activeProfile = stats?.active_profile

  const weightBar = (weight: number) => {
    const pct = ((weight + 1) / 2) * 100
    const color = weight >= 0.4 ? 'var(--green)' : weight >= 0 ? 'var(--cyan)' : weight >= -0.4 ? '#FF6B00' : 'var(--red)'
    return (
      <div style={{ width: 60, height: 4, background: 'rgba(255,255,255,0.08)', borderRadius: 2, position: 'relative' }}>
        <div style={{ position: 'absolute', left: '50%', top: 0, bottom: 0, width: 1, background: 'rgba(255,255,255,0.2)' }} />
        <div style={{
          position: 'absolute',
          left: weight >= 0 ? '50%' : `${pct}%`,
          width: `${Math.abs(weight) * 50}%`,
          height: '100%',
          background: color,
          borderRadius: 2,
        }} />
      </div>
    )
  }

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 0, overflow: 'hidden' }}>

      {/* Header */}
      <div style={{
        padding: '8px 12px',
        borderBottom: '1px solid rgba(0,212,255,0.1)',
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
      }}>
        <span style={{ fontFamily: 'var(--font-title)', fontSize: 9, letterSpacing: '0.25em', color: 'var(--cyan)' }}>
          ✦ DESIGN INTELLIGENCE
        </span>
        <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          {stats && (
            <span style={dim(8)}>{stats.node_count} taste nodes</span>
          )}
          <button className="hud-btn" onClick={onRefresh} style={{ padding: '2px 8px', fontSize: 8 }}>↻</button>
        </div>
      </div>

      {/* Active profile badge */}
      {activeProfile && (
        <div style={{
          padding: '6px 12px',
          background: 'rgba(0,212,255,0.04)',
          borderBottom: '1px solid rgba(0,212,255,0.08)',
          display: 'flex', alignItems: 'center', gap: 8,
        }}>
          <div style={{ width: 5, height: 5, background: 'var(--cyan)', boxShadow: '0 0 6px var(--cyan)' }} />
          <span style={{ fontFamily: 'var(--font-title)', fontSize: 8, letterSpacing: '0.15em', color: 'var(--cyan)' }}>
            {activeProfile}
          </span>
          <span style={dim(8)}>{stats?.profiles.find(p => p.name === activeProfile)?.description ?? ''}</span>
        </div>
      )}

      {/* Tabs */}
      <div style={{ display: 'flex', borderBottom: '1px solid rgba(255,255,255,0.06)' }}>
        {(['profiles', 'taste', 'rules', 'vision'] as const).map(t => (
          <button key={t} onClick={() => setTab(t)} className="hud-btn" style={{
            flex: 1, padding: '5px 2px', fontSize: 8, letterSpacing: '0.1em',
            border: 'none', borderBottom: `2px solid ${tab === t ? 'var(--cyan)' : 'transparent'}`,
            borderRadius: 0, background: tab === t ? 'rgba(0,212,255,0.04)' : 'transparent',
            color: tab === t ? 'var(--cyan)' : 'var(--text-dim)',
          }}>
            {t === 'profiles' ? '◈ PROFILES' : t === 'taste' ? '◉ TASTE' : t === 'rules' ? '✦ RULES' : '📷 VISION'}
          </button>
        ))}
      </div>

      {/* Tab content */}
      <div style={{ flex: 1, overflowY: 'auto', padding: 12 }}>

        {/* PROFILES TAB */}
        {tab === 'profiles' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <span style={{ ...dim(8), letterSpacing: '0.2em', display: 'block', marginBottom: 4 }}>
              DESIGN LANGUAGE
            </span>
            {BUILT_IN_PROFILES.map(p => (
              <button
                key={p.id}
                onClick={() => onSetProfile(p.id)}
                className="hud-btn"
                style={{
                  width: '100%', textAlign: 'left', padding: '8px 10px',
                  border: `1px solid ${activeProfile === p.id ? p.color : 'rgba(255,255,255,0.06)'}`,
                  background: activeProfile === p.id ? `${p.color}10` : 'rgba(255,255,255,0.01)',
                  display: 'flex', alignItems: 'center', gap: 10,
                  transition: 'all 0.15s',
                }}
              >
                <div style={{
                  width: 8, height: 8, background: p.color,
                  boxShadow: activeProfile === p.id ? `0 0 8px ${p.color}` : 'none',
                  flexShrink: 0,
                }} />
                <div style={{ flex: 1 }}>
                  <div style={{ fontFamily: 'var(--font-title)', fontSize: 9, letterSpacing: '0.15em', color: activeProfile === p.id ? p.color : 'var(--text)' }}>
                    {p.label}
                  </div>
                  <div style={dim(8)}>{p.desc}</div>
                </div>
                {activeProfile === p.id && (
                  <span style={{ fontFamily: 'var(--font-mono)', fontSize: 8, color: p.color }}>ACTIVE</span>
                )}
              </button>
            ))}

            <div style={{ marginTop: 4, borderTop: '1px solid rgba(255,255,255,0.06)', paddingTop: 10 }}>
              <span style={{ ...dim(8), letterSpacing: '0.2em', display: 'block', marginBottom: 8 }}>APPLY DESIGN INTENT</span>
              <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4, marginBottom: 8 }}>
                {INTENT_PRESETS.map(intent => (
                  <button key={intent} className="hud-btn" onClick={() => onApplyIntent(intent)}
                    style={{ padding: '3px 8px', fontSize: 8, letterSpacing: '0.08em' }}>
                    {intent}
                  </button>
                ))}
              </div>
              <div style={{ display: 'flex', gap: 6 }}>
                <input
                  value={intentInput}
                  onChange={e => setIntentInput(e.target.value)}
                  onKeyDown={e => { if (e.key === 'Enter' && intentInput) { onApplyIntent(intentInput); setIntentInput('') } }}
                  placeholder="Custom intent..."
                  style={{ flex: 1, background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.1)', color: 'var(--text)', padding: '4px 8px', fontFamily: 'var(--font-hud)', fontSize: 10 }}
                />
                <button className="hud-btn" onClick={() => { if (intentInput) { onApplyIntent(intentInput); setIntentInput('') } }}
                  style={{ padding: '4px 10px', fontSize: 9, borderColor: 'var(--cyan)', color: 'var(--cyan)' }}>
                  →
                </button>
              </div>
            </div>
          </div>
        )}

        {/* TASTE TAB */}
        {tab === 'taste' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>

            {/* Quick actions */}
            <div style={{ display: 'flex', gap: 6 }}>
              <button className="hud-btn" onClick={onCritique}
                style={{ flex: 1, padding: '6px', fontSize: 8, borderColor: 'var(--orange)', color: 'var(--orange)' }}>
                🔍 CRITIQUE SCREEN
              </button>
              <button className="hud-btn" onClick={onExplain}
                style={{ flex: 1, padding: '6px', fontSize: 8, borderColor: 'var(--cyan)', color: 'var(--cyan)' }}>
                💬 EXPLAIN WHY
              </button>
            </div>

            {/* Strong likes */}
            {stats?.strong_likes && stats.strong_likes.length > 0 && (
              <div>
                <span style={{ ...dim(8), letterSpacing: '0.2em', color: 'var(--green)', display: 'block', marginBottom: 6 }}>
                  STRONG PREFERENCES
                </span>
                {stats.strong_likes.map((label, i) => (
                  <div key={i} style={{
                    display: 'flex', alignItems: 'center', gap: 8, padding: '4px 0',
                    borderBottom: '1px solid rgba(255,255,255,0.04)',
                  }}>
                    <span style={{ color: 'var(--green)', fontSize: 9, fontFamily: 'var(--font-mono)' }}>✓</span>
                    <span style={{ ...hud(10), flex: 1 }}>{label}</span>
                  </div>
                ))}
              </div>
            )}

            {/* Strong rejections */}
            {stats?.strong_rejections && stats.strong_rejections.length > 0 && (
              <div>
                <span style={{ ...dim(8), letterSpacing: '0.2em', color: 'var(--red)', display: 'block', marginBottom: 6 }}>
                  STRONG REJECTIONS
                </span>
                {stats.strong_rejections.map((label, i) => (
                  <div key={i} style={{
                    display: 'flex', alignItems: 'center', gap: 8, padding: '4px 0',
                    borderBottom: '1px solid rgba(255,255,255,0.04)',
                  }}>
                    <span style={{ color: 'var(--red)', fontSize: 9, fontFamily: 'var(--font-mono)' }}>✗</span>
                    <span style={{ ...hud(10), flex: 1 }}>{label}</span>
                  </div>
                ))}
              </div>
            )}

            {/* Taste trends */}
            {stats?.trends && stats.trends.length > 0 && (
              <div style={{ padding: 10, border: '1px solid rgba(255,255,255,0.06)' }}>
                <span style={{ ...dim(8), letterSpacing: '0.2em', display: 'block', marginBottom: 6 }}>EVOLVING TASTE</span>
                {stats.trends.map((t, i) => (
                  <div key={i} style={{ display: 'flex', gap: 6, alignItems: 'center', marginBottom: 4 }}>
                    <span style={dim(8)}>{t.category}</span>
                    <span style={{ fontFamily: 'var(--font-mono)', fontSize: 8, color: t.delta > 0 ? 'var(--green)' : 'var(--red)' }}>
                      {t.direction} {t.delta > 0 ? '↑' : '↓'}
                    </span>
                  </div>
                ))}
              </div>
            )}

            {/* Vision board count */}
            {stats && (
              <div style={{ ...dim(9), textAlign: 'center', padding: '8px 0' }}>
                {stats.vision_boards} vision boards analyzed · {stats.node_count} taste nodes
              </div>
            )}

            {(!stats?.strong_likes?.length && !stats?.strong_rejections?.length) && (
              <div style={{ ...dim(), textAlign: 'center', padding: '20px 0', lineHeight: 1.8 }}>
                Taste graph is empty.<br />
                Make design changes to start learning.
              </div>
            )}
          </div>
        )}

        {/* RULES TAB */}
        {tab === 'rules' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>

            {/* Hard rules */}
            {stats?.explicit_rules && stats.explicit_rules.length > 0 && (
              <div>
                <span style={{ ...dim(8), letterSpacing: '0.2em', color: 'var(--cyan)', display: 'block', marginBottom: 6 }}>
                  HARD RULES — ALWAYS
                </span>
                {stats.explicit_rules.map((rule, i) => (
                  <div key={i} style={{
                    padding: '5px 8px', marginBottom: 4,
                    border: '1px solid rgba(0,212,255,0.15)',
                    background: 'rgba(0,212,255,0.03)',
                    fontFamily: 'var(--font-hud)', fontSize: 10, color: 'var(--text)',
                  }}>
                    ✦ {rule}
                  </div>
                ))}
              </div>
            )}

            {/* Hard bans */}
            {stats?.explicit_rejections && stats.explicit_rejections.length > 0 && (
              <div>
                <span style={{ ...dim(8), letterSpacing: '0.2em', color: 'var(--red)', display: 'block', marginBottom: 6 }}>
                  HARD BANS — NEVER
                </span>
                {stats.explicit_rejections.map((ban, i) => (
                  <div key={i} style={{
                    padding: '5px 8px', marginBottom: 4,
                    border: '1px solid rgba(255,51,85,0.2)',
                    background: 'rgba(255,51,85,0.04)',
                    fontFamily: 'var(--font-hud)', fontSize: 10, color: 'var(--text)',
                  }}>
                    ✗ {ban}
                  </div>
                ))}
              </div>
            )}

            {/* Add rule */}
            <div style={{ padding: '10px', border: '1px solid rgba(255,255,255,0.08)', marginTop: 4 }}>
              <span style={{ ...dim(8), letterSpacing: '0.2em', display: 'block', marginBottom: 8 }}>ADD DESIGN RULE</span>
              <input
                value={ruleInput}
                onChange={e => setRuleInput(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter' && ruleInput) { onAddRule(ruleInput); setRuleInput('') } }}
                placeholder="Always use dark backgrounds..."
                style={{ width: '100%', marginBottom: 8, background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.1)', color: 'var(--text)', padding: '5px 8px', fontFamily: 'var(--font-hud)', fontSize: 11 }}
              />
              <button className="hud-btn" onClick={() => { if (ruleInput) { onAddRule(ruleInput); setRuleInput('') } }}
                style={{ width: '100%', padding: '6px', fontSize: 9, borderColor: 'var(--cyan)', color: 'var(--cyan)' }}>
                + ADD RULE
              </button>
              <div style={{ ...dim(8), marginTop: 6, textAlign: 'center' }}>
                Or say: "CORVUS, always..." / "CORVUS, never..."
              </div>
            </div>

            {(!stats?.explicit_rules?.length && !stats?.explicit_rejections?.length) && (
              <div style={{ ...dim(), textAlign: 'center', padding: '20px 0', lineHeight: 1.8 }}>
                No rules set yet.<br />
                Say "always use tight spacing" or<br />
                "never use rounded corners".
              </div>
            )}
          </div>
        )}

        {/* VISION BOARD TAB */}
        {tab === 'vision' && (
          <div style={{ display: 'flex', flexDirection: 'column', gap: 10 }}>
            <div style={{
              padding: 16, border: '1px solid rgba(0,212,255,0.15)',
              textAlign: 'center',
              background: 'rgba(0,212,255,0.02)',
            }}>
              <div style={{ fontFamily: 'var(--font-title)', fontSize: 10, letterSpacing: '0.2em', color: 'var(--cyan)', marginBottom: 8 }}>
                INGEST DESIGN REFERENCE
              </div>
              <div style={dim(9)}>
                Point CORVUS camera at a design reference,<br />
                UI screenshot, or aesthetic inspiration.
              </div>
              <button className="hud-btn" onClick={onIngestScreenshot}
                style={{ marginTop: 12, width: '100%', padding: '10px', fontSize: 10, borderColor: 'var(--cyan)', color: 'var(--cyan)', letterSpacing: '0.15em' }}>
                📷 ANALYZE CURRENT VIEW
              </button>
            </div>

            {/* Show last result */}
            {lastResult && (
              <div style={{ padding: 10, border: '1px solid rgba(0,212,255,0.15)', background: 'rgba(0,212,255,0.02)' }}>
                <span style={{ ...dim(8), letterSpacing: '0.2em', color: 'var(--cyan)', display: 'block', marginBottom: 6 }}>
                  LAST ANALYSIS — {lastResult.source?.toUpperCase()}
                </span>
                {lastResult.result && (
                  <div style={{ fontFamily: 'var(--font-hud)', fontSize: 11, color: 'var(--text)', lineHeight: 1.6, whiteSpace: 'pre-wrap' }}>
                    {typeof lastResult.result === 'string' ? lastResult.result : JSON.stringify(lastResult.result, null, 2)}
                  </div>
                )}
                {lastResult.parameters && (
                  <div>
                    {Object.entries(lastResult.parameters).map(([k, v]) => (
                      <div key={k} style={{ display: 'flex', gap: 8, marginBottom: 4 }}>
                        <span style={{ ...dim(8), minWidth: 60 }}>{k.toUpperCase()}</span>
                        <span style={{ fontFamily: 'var(--font-hud)', fontSize: 10, color: 'var(--text)' }}>{String(v)}</span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}

            <div style={{ ...dim(8), textAlign: 'center', lineHeight: 1.7 }}>
              CORVUS extracts: palette · spacing · typography<br />
              emotional tone · density · motion language
            </div>
          </div>
        )}
      </div>
    </div>
  )
}
