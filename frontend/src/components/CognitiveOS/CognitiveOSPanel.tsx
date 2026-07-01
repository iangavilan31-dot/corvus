import React, { useState, useEffect } from 'react';

interface Goal {
  id: number;
  title: string;
  description: string;
  category: string;
  target_date: string;
  progress: number;
  status: string;
  milestones: { text: string; done: boolean }[];
  created: string;
}

interface ShadowSession {
  session_id: string;
  context: { summary?: string; task?: string; active_files?: string[] };
  last_active: string;
}

interface FocusEntry {
  intent: string;
  source: string;
  confidence: number;
  ts: number;
}

interface CognitiveOSPanelProps {
  send: (msg: object) => void;
}

type Tab = 'GOALS' | 'SHADOW' | 'ROUTINE' | 'PROCRASTINATION' | 'INTENT';

export default function CognitiveOSPanel({ send }: CognitiveOSPanelProps) {
  const [activeTab, setActiveTab] = useState<Tab>('GOALS');
  const [goals, setGoals] = useState<Goal[]>([]);
  const [shadowSessions, setShadowSessions] = useState<ShadowSession[]>([]);
  const [procStatus, setProcStatus] = useState<any>(null);
  const [intentStack, setIntentStack] = useState<{ stack: FocusEntry[]; current_focus: string | null }>({
    stack: [], current_focus: null,
  });
  const [routine, setRoutine] = useState<any>(null);
  const [newGoalTitle, setNewGoalTitle] = useState('');
  const [newGoalDate, setNewGoalDate] = useState('');
  const [newGoalCat, setNewGoalCat] = useState('general');

  // Subscribe to WS via the shared window event (dispatched by useCorvus)
  useEffect(() => {
    const handler = (e: Event) => {
      try {
        const msg = (e as CustomEvent).detail;
        if (msg.type === 'goals_update') setGoals(msg.data.goals || []);
        if (msg.type === 'shadow_sessions') setShadowSessions(msg.data.sessions || []);
        if (msg.type === 'procrastination_status') setProcStatus(msg.data);
        if (msg.type === 'intent_stack') setIntentStack(msg.data);
        if (msg.type === 'routine_status') setRoutine(msg.data);
      } catch {}
    };
    window.addEventListener('corvus_ws', handler);
    return () => window.removeEventListener('corvus_ws', handler);
  }, []);

  // Auto-load on tab switch
  useEffect(() => {
    if (activeTab === 'GOALS') send({ type: 'goal_list', data: {} });
    if (activeTab === 'SHADOW') send({ type: 'shadow_sessions', data: {} });
    if (activeTab === 'PROCRASTINATION') send({ type: 'procrastination_status', data: {} });
    if (activeTab === 'INTENT') send({ type: 'intent_stack', data: {} });
    if (activeTab === 'ROUTINE') send({ type: 'routine_status', data: {} });
  }, [activeTab, send]);

  const addGoal = () => {
    if (!newGoalTitle.trim()) return;
    send({
      type: 'goal_add',
      data: {
        title: newGoalTitle.trim(),
        category: newGoalCat,
        target_date: newGoalDate,
      },
    });
    setNewGoalTitle('');
    setNewGoalDate('');
  };

  const scoreColor = (score: number) => {
    if (score < 0.35) return '#00D4FF';
    if (score < 0.6) return '#FF9500';
    return '#FF3B30';
  };

  const tabs: Tab[] = ['GOALS', 'SHADOW', 'ROUTINE', 'PROCRASTINATION', 'INTENT'];

  return (
    <div style={{
      background: '#000508',
      border: '1px solid #00D4FF33',
      color: '#E0F4FF',
      fontFamily: 'Share Tech Mono, monospace',
      fontSize: 12,
      height: '100%',
      display: 'flex',
      flexDirection: 'column',
    }}>
      {/* Header */}
      <div style={{
        padding: '8px 12px',
        borderBottom: '1px solid #00D4FF22',
        display: 'flex',
        alignItems: 'center',
        gap: 8,
      }}>
        <span style={{ color: '#00D4FF', fontFamily: 'Orbitron, monospace', fontSize: 11, letterSpacing: 2 }}>
          ◈ COGNITIVE OS
        </span>
        <div style={{ flex: 1 }} />
        <button
          onClick={() => send({ type: 'cognitive_dashboard', data: {} })}
          style={{
            background: 'none', border: '1px solid #00D4FF44', color: '#00D4FF88',
            fontSize: 10, padding: '2px 8px', cursor: 'pointer', letterSpacing: 1,
          }}
        >
          REFRESH
        </button>
      </div>

      {/* Tabs */}
      <div style={{ display: 'flex', borderBottom: '1px solid #00D4FF22' }}>
        {tabs.map(t => (
          <button
            key={t}
            onClick={() => setActiveTab(t)}
            style={{
              flex: 1,
              background: activeTab === t ? '#00D4FF15' : 'none',
              border: 'none',
              borderBottom: activeTab === t ? '1px solid #00D4FF' : '1px solid transparent',
              color: activeTab === t ? '#00D4FF' : '#00D4FF55',
              fontSize: 9,
              padding: '6px 2px',
              cursor: 'pointer',
              letterSpacing: 1,
              fontFamily: 'Share Tech Mono, monospace',
            }}
          >
            {t}
          </button>
        ))}
      </div>

      {/* Content */}
      <div style={{ flex: 1, overflow: 'auto', padding: 10 }}>

        {/* ── GOALS ── */}
        {activeTab === 'GOALS' && (
          <div>
            {/* Add goal */}
            <div style={{
              border: '1px solid #00D4FF22',
              padding: 8,
              marginBottom: 10,
              background: '#00D4FF08',
            }}>
              <div style={{ color: '#00D4FF88', fontSize: 9, letterSpacing: 1, marginBottom: 6 }}>
                NEW GOAL
              </div>
              <input
                value={newGoalTitle}
                onChange={e => setNewGoalTitle(e.target.value)}
                onKeyDown={e => e.key === 'Enter' && addGoal()}
                placeholder="Goal title..."
                style={{
                  width: '100%', background: 'transparent', border: '1px solid #00D4FF33',
                  color: '#E0F4FF', fontSize: 12, padding: '4px 6px',
                  fontFamily: 'Share Tech Mono, monospace', marginBottom: 4, boxSizing: 'border-box',
                }}
              />
              <div style={{ display: 'flex', gap: 4 }}>
                <select
                  value={newGoalCat}
                  onChange={e => setNewGoalCat(e.target.value)}
                  style={{
                    flex: 1, background: '#000508', border: '1px solid #00D4FF33',
                    color: '#E0F4FF', fontSize: 11, padding: '3px 4px',
                    fontFamily: 'Share Tech Mono, monospace',
                  }}
                >
                  {['general', 'trading', 'code', 'health', 'finance', 'learning'].map(c => (
                    <option key={c} value={c}>{c}</option>
                  ))}
                </select>
                <input
                  type="date"
                  value={newGoalDate}
                  onChange={e => setNewGoalDate(e.target.value)}
                  style={{
                    flex: 1, background: '#000508', border: '1px solid #00D4FF33',
                    color: '#E0F4FF', fontSize: 11, padding: '3px 4px',
                    fontFamily: 'Share Tech Mono, monospace',
                  }}
                />
                <button
                  onClick={addGoal}
                  style={{
                    background: '#00D4FF22', border: '1px solid #00D4FF44',
                    color: '#00D4FF', fontSize: 10, padding: '3px 10px',
                    cursor: 'pointer', fontFamily: 'Share Tech Mono, monospace', letterSpacing: 1,
                  }}
                >
                  ADD
                </button>
              </div>
            </div>

            {/* Goal list */}
            {goals.length === 0 ? (
              <div style={{ color: '#00D4FF44', textAlign: 'center', padding: 20, fontSize: 11 }}>
                No active goals. Add one above.
              </div>
            ) : goals.map(g => (
              <div
                key={g.id}
                style={{
                  border: '1px solid #00D4FF22',
                  padding: 8,
                  marginBottom: 6,
                  background: '#00D4FF05',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                  <span style={{ color: '#00D4FF88', fontSize: 9, letterSpacing: 1 }}>
                    [{g.category.toUpperCase()}]
                  </span>
                  <span style={{ flex: 1, color: '#E0F4FF', fontSize: 12 }}>{g.title}</span>
                  {g.target_date && (
                    <span style={{ color: '#FF6B0088', fontSize: 9 }}>{g.target_date}</span>
                  )}
                </div>

                {/* Progress bar */}
                <div style={{ marginBottom: 4 }}>
                  <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 2 }}>
                    <span style={{ color: '#00D4FF66', fontSize: 9 }}>PROGRESS</span>
                    <span style={{ color: '#00D4FF', fontSize: 9 }}>{(g.progress * 100).toFixed(0)}%</span>
                  </div>
                  <div style={{ height: 3, background: '#00D4FF15', position: 'relative' }}>
                    <div style={{
                      height: '100%',
                      width: `${g.progress * 100}%`,
                      background: g.progress >= 1 ? '#00FF88' : '#00D4FF',
                      transition: 'width 0.3s',
                    }} />
                  </div>
                </div>

                {/* Progress slider */}
                <input
                  type="range"
                  min={0} max={100}
                  value={Math.round(g.progress * 100)}
                  onChange={e => send({ type: 'goal_progress', data: { id: g.id, progress: parseInt(e.target.value) / 100 } })}
                  style={{ width: '100%', accentColor: '#00D4FF', cursor: 'pointer' }}
                />

                {/* Milestones */}
                {g.milestones.length > 0 && (
                  <div style={{ marginTop: 6 }}>
                    {g.milestones.map((m, i) => (
                      <div
                        key={i}
                        onClick={() => !m.done && send({ type: 'goal_milestone', data: { id: g.id, milestone_index: i } })}
                        style={{
                          display: 'flex', alignItems: 'center', gap: 6,
                          cursor: m.done ? 'default' : 'pointer',
                          opacity: m.done ? 0.5 : 1,
                          padding: '2px 0',
                        }}
                      >
                        <span style={{ color: m.done ? '#00FF88' : '#00D4FF44', fontSize: 10 }}>
                          {m.done ? '✓' : '○'}
                        </span>
                        <span style={{
                          fontSize: 10,
                          color: m.done ? '#00D4FF66' : '#C0D8E8',
                          textDecoration: m.done ? 'line-through' : 'none',
                        }}>
                          {m.text}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {/* ── SHADOW ── */}
        {activeTab === 'SHADOW' && (
          <div>
            <div style={{ color: '#00D4FF66', fontSize: 9, letterSpacing: 1, marginBottom: 8 }}>
              INTERRUPTED SESSIONS — LAST 24H
            </div>
            {shadowSessions.length === 0 ? (
              <div style={{ color: '#00D4FF44', textAlign: 'center', padding: 20, fontSize: 11 }}>
                No interrupted sessions.
              </div>
            ) : shadowSessions.map(s => (
              <div
                key={s.session_id}
                style={{
                  border: '1px solid #FF6B0033',
                  padding: 8,
                  marginBottom: 6,
                  background: '#FF6B0008',
                }}
              >
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 4 }}>
                  <span style={{ color: '#FF6B0088', fontSize: 9 }}>⚑ {s.last_active}</span>
                  <span style={{ flex: 1, color: '#E0F4FF', fontSize: 11 }}>
                    {s.context.summary || s.context.task || 'Unknown task'}
                  </span>
                  <button
                    onClick={() => send({ type: 'shadow_resume', data: { session_id: s.session_id } })}
                    style={{
                      background: '#FF6B0022', border: '1px solid #FF6B0044',
                      color: '#FF6B00', fontSize: 9, padding: '2px 8px',
                      cursor: 'pointer', letterSpacing: 1,
                    }}
                  >
                    RESUME
                  </button>
                </div>
                {s.context.active_files && s.context.active_files.length > 0 && (
                  <div style={{ color: '#00D4FF55', fontSize: 9 }}>
                    Files: {s.context.active_files.slice(0, 3).join(', ')}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}

        {/* ── ROUTINE ── */}
        {activeTab === 'ROUTINE' && (
          <div>
            {routine ? (
              <>
                <div style={{
                  border: '1px solid #00D4FF22', padding: 10, marginBottom: 10, background: '#00D4FF08',
                }}>
                  <div style={{ color: '#00D4FF88', fontSize: 9, letterSpacing: 1, marginBottom: 6 }}>
                    CURRENT HOUR ({routine.profile.hour}:00)
                  </div>
                  <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: 8 }}>
                    {[
                      { label: 'ENERGY', value: routine.profile.avg_energy },
                      { label: 'FOCUS', value: routine.profile.avg_focus },
                    ].map(({ label, value }) => (
                      <div key={label}>
                        <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 3 }}>
                          <span style={{ color: '#00D4FF55', fontSize: 9 }}>{label}</span>
                          <span style={{ color: '#00D4FF', fontSize: 9 }}>{(value * 100).toFixed(0)}%</span>
                        </div>
                        <div style={{ height: 4, background: '#00D4FF15' }}>
                          <div style={{
                            height: '100%', width: `${value * 100}%`,
                            background: scoreColor(1 - value),
                          }} />
                        </div>
                      </div>
                    ))}
                  </div>
                  <div style={{ color: '#00D4FF44', fontSize: 9, marginTop: 6 }}>
                    Based on {routine.profile.sample_count} sessions
                  </div>
                </div>

                {routine.peak_hours.length > 0 && (
                  <div style={{ border: '1px solid #00D4FF22', padding: 10, background: '#00D4FF08' }}>
                    <div style={{ color: '#00D4FF88', fontSize: 9, letterSpacing: 1, marginBottom: 6 }}>
                      PEAK PRODUCTIVITY HOURS
                    </div>
                    <div style={{ display: 'flex', gap: 8 }}>
                      {routine.peak_hours.map((h: number, i: number) => (
                        <div
                          key={h}
                          style={{
                            flex: 1, textAlign: 'center', padding: '6px 0',
                            border: `1px solid ${i === 0 ? '#00D4FF' : '#00D4FF44'}`,
                            background: i === 0 ? '#00D4FF15' : 'transparent',
                          }}
                        >
                          <div style={{ color: i === 0 ? '#00D4FF' : '#00D4FF88', fontSize: 13, fontFamily: 'Orbitron, monospace' }}>
                            {String(h).padStart(2, '0')}:00
                          </div>
                          <div style={{ color: '#00D4FF44', fontSize: 8, letterSpacing: 1 }}>
                            {i === 0 ? 'PEAK' : `#${i + 1}`}
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </>
            ) : (
              <div style={{ color: '#00D4FF44', textAlign: 'center', padding: 20, fontSize: 11 }}>
                Loading routine data...
              </div>
            )}
          </div>
        )}

        {/* ── PROCRASTINATION ── */}
        {activeTab === 'PROCRASTINATION' && (
          <div>
            {procStatus ? (
              <>
                <div style={{
                  border: `1px solid ${scoreColor(procStatus.distraction_score)}44`,
                  padding: 10,
                  marginBottom: 10,
                  background: `${scoreColor(procStatus.distraction_score)}08`,
                }}>
                  <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 8 }}>
                    <span style={{ color: '#00D4FF66', fontSize: 9, letterSpacing: 1 }}>DISTRACTION SCORE</span>
                    <span style={{
                      fontFamily: 'Orbitron, monospace', fontSize: 20,
                      color: scoreColor(procStatus.distraction_score),
                    }}>
                      {(procStatus.distraction_score * 100).toFixed(0)}%
                    </span>
                    <span style={{
                      fontSize: 9, letterSpacing: 1,
                      color: scoreColor(procStatus.distraction_score),
                    }}>
                      {procStatus.level.toUpperCase()}
                    </span>
                  </div>
                  <div style={{ height: 4, background: '#00D4FF15' }}>
                    <div style={{
                      height: '100%',
                      width: `${procStatus.distraction_score * 100}%`,
                      background: scoreColor(procStatus.distraction_score),
                      transition: 'width 0.5s',
                    }} />
                  </div>
                </div>

                {procStatus.recent_events?.length > 0 && (
                  <div style={{ border: '1px solid #00D4FF22', padding: 8 }}>
                    <div style={{ color: '#00D4FF66', fontSize: 9, letterSpacing: 1, marginBottom: 6 }}>
                      RECENT EVENTS
                    </div>
                    {procStatus.recent_events.map((e: any, i: number) => (
                      <div
                        key={i}
                        style={{
                          display: 'flex', gap: 8, padding: '3px 0',
                          borderBottom: '1px solid #00D4FF11',
                          color: e.distraction ? '#FF3B3088' : '#00D4FF66',
                          fontSize: 10,
                        }}
                      >
                        <span>{e.distraction ? '⚠' : '·'}</span>
                        <span style={{ flex: 1, overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>
                          {e.app}
                        </span>
                        <span style={{ color: '#00D4FF33' }}>{e.type}</span>
                      </div>
                    ))}
                  </div>
                )}

                <button
                  onClick={() => send({ type: 'procrastination_status', data: {} })}
                  style={{
                    marginTop: 8, width: '100%',
                    background: 'none', border: '1px solid #00D4FF33',
                    color: '#00D4FF88', fontSize: 10, padding: '4px 0',
                    cursor: 'pointer', letterSpacing: 1,
                  }}
                >
                  REFRESH
                </button>
              </>
            ) : (
              <div style={{ color: '#00D4FF44', textAlign: 'center', padding: 20, fontSize: 11 }}>
                Loading procrastination monitor...
              </div>
            )}
          </div>
        )}

        {/* ── INTENT ── */}
        {activeTab === 'INTENT' && (
          <div>
            {intentStack.current_focus && (
              <div style={{
                border: '1px solid #00D4FF44',
                padding: 10,
                marginBottom: 10,
                background: '#00D4FF10',
              }}>
                <div style={{ color: '#00D4FF88', fontSize: 9, letterSpacing: 1, marginBottom: 4 }}>
                  CURRENT FOCUS
                </div>
                <div style={{ color: '#00D4FF', fontSize: 13 }}>
                  {intentStack.current_focus}
                </div>
              </div>
            )}

            <div style={{ color: '#00D4FF66', fontSize: 9, letterSpacing: 1, marginBottom: 6 }}>
              FOCUS STACK
            </div>
            {intentStack.stack.length === 0 ? (
              <div style={{ color: '#00D4FF44', textAlign: 'center', padding: 20, fontSize: 11 }}>
                No intent data yet. Use terminal commands and voice to build context.
              </div>
            ) : [...intentStack.stack].reverse().map((f, i) => (
              <div
                key={i}
                style={{
                  border: '1px solid #00D4FF22',
                  padding: 6,
                  marginBottom: 4,
                  background: i === 0 ? '#00D4FF10' : 'transparent',
                  opacity: 1 - i * 0.15,
                }}
              >
                <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
                  <span style={{ color: '#00D4FF55', fontSize: 9 }}>[{f.source.toUpperCase()}]</span>
                  <span style={{ flex: 1, color: '#C0D8E8', fontSize: 11 }}>{f.intent}</span>
                  <span style={{ color: '#00D4FF44', fontSize: 9 }}>
                    {(f.confidence * 100).toFixed(0)}%
                  </span>
                </div>
              </div>
            ))}

            <button
              onClick={() => send({ type: 'intent_stack', data: {} })}
              style={{
                marginTop: 8, width: '100%',
                background: 'none', border: '1px solid #00D4FF33',
                color: '#00D4FF88', fontSize: 10, padding: '4px 0',
                cursor: 'pointer', letterSpacing: 1,
              }}
            >
              REFRESH
            </button>
          </div>
        )}
      </div>
    </div>
  );
}
