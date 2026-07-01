import { useState } from 'react'
import { StudyStatusData, StudyPacketData, MusicTheoryResult, MusicTheoryStatus } from '../../types/corvus'

interface Props {
  studyStatus: StudyStatusData | null
  currentPacket: StudyPacketData | null
  studyAssist: string
  musicResult: MusicTheoryResult | null
  musicStatus: MusicTheoryStatus | null
  onSetPacket: (name: string, subject: string) => void
  onStudyAsk: (question: string) => void
  onMusicAsk: (question: string, level?: string) => void
  onMusicExercise: (concept: string) => void
  onMusicSetLevel: (level: string) => void
  onAnalyzeSheetMusic: () => void
  onUpdateCompletion: (pct: number) => void
}

const SUBJECTS = ['biology', 'chemistry', 'history', 'math', 'physics', 'english', 'music', 'spanish', 'general']
const MUSIC_LEVELS = ['beginner', 'intermediate', 'ap', 'college', 'jazz']
const MUSIC_CONCEPTS = ['intervals', 'chord_quality', 'key_signatures', 'roman_numerals', 'voice_leading', 'cadences', 'scales', 'figured_bass', 'modulation']

export function StudyPanel({
  studyStatus, currentPacket, studyAssist, musicResult, musicStatus,
  onSetPacket, onStudyAsk, onMusicAsk, onMusicExercise, onMusicSetLevel, onAnalyzeSheetMusic, onUpdateCompletion,
}: Props) {
  const [tab, setTab] = useState<'study' | 'music'>('study')
  const [packetName, setPacketName] = useState('')
  const [packetSubject, setPacketSubject] = useState('general')
  const [question, setQuestion] = useState('')
  const [completion, setCompletion] = useState(0)

  const hudText = (size: number = 11) => ({
    fontFamily: 'var(--font-hud)',
    fontSize: size,
    color: 'var(--text)',
  })

  const dimText = (size = 9) => ({
    fontFamily: 'var(--font-mono)',
    fontSize: size,
    color: 'var(--text-dim)',
  })

  const labelStyle = { ...dimText(9), letterSpacing: '0.2em', marginBottom: 4, display: 'block' as const }

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 12, padding: 12, overflowY: 'auto' }}>
      {/* Physical Study Mode indicator */}
      {studyStatus?.active && (
        <div style={{
          display: 'flex', alignItems: 'center', gap: 8,
          padding: '6px 10px',
          border: '1px solid var(--green)',
          background: 'rgba(0, 255, 136, 0.06)',
        }}>
          <div style={{
            width: 7, height: 7, borderRadius: '50%',
            background: 'var(--green)', boxShadow: '0 0 8px var(--green)',
            animation: 'pulse 2s infinite',
          }} />
          <span style={{ fontFamily: 'var(--font-title)', fontSize: 10, letterSpacing: '0.2em', color: 'var(--green)' }}>
            PHYSICAL STUDY MODE
          </span>
          {studyStatus.session && (
            <span style={dimText()}>
              {studyStatus.session.duration_minutes.toFixed(0)} min · {studyStatus.session.packet_count} packets
            </span>
          )}
        </div>
      )}

      {/* Tabs */}
      <div style={{ display: 'flex', gap: 4, borderBottom: '1px solid rgba(255,255,255,0.06)', paddingBottom: 8 }}>
        {(['study', 'music'] as const).map(t => (
          <button key={t} onClick={() => setTab(t)} className="hud-btn" style={{
            padding: '4px 12px', fontSize: 9,
            borderColor: tab === t ? 'var(--cyan)' : 'rgba(255,255,255,0.1)',
            color: tab === t ? 'var(--cyan)' : 'var(--text-dim)',
            letterSpacing: '0.2em',
          }}>
            {t === 'study' ? '📚 STUDY' : '🎵 MUSIC THEORY'}
          </button>
        ))}
      </div>

      {tab === 'study' && (
        <>
          {/* Set Packet */}
          <div style={{ padding: '10px', border: '1px solid rgba(255,255,255,0.08)' }}>
            <span style={labelStyle}>SET STUDY PACKET</span>
            <input
              value={packetName}
              onChange={e => setPacketName(e.target.value)}
              placeholder="Biology POGIL Ch. 5..."
              style={{ width: '100%', marginBottom: 6, background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.1)', color: 'var(--text)', padding: '5px 8px', fontFamily: 'var(--font-hud)', fontSize: 11 }}
            />
            <div style={{ display: 'flex', gap: 6, marginBottom: 6 }}>
              <select
                value={packetSubject}
                onChange={e => setPacketSubject(e.target.value)}
                style={{ flex: 1, background: 'rgba(0,5,12,0.9)', border: '1px solid rgba(255,255,255,0.1)', color: 'var(--text)', padding: '4px 6px', fontFamily: 'var(--font-mono)', fontSize: 10 }}
              >
                {SUBJECTS.map(s => <option key={s} value={s}>{s}</option>)}
              </select>
              <button className="hud-btn" onClick={() => { if (packetName) { onSetPacket(packetName, packetSubject); setPacketName('') } }}
                style={{ padding: '4px 12px', fontSize: 9, borderColor: 'var(--cyan)', color: 'var(--cyan)' }}>
                SET
              </button>
            </div>
          </div>

          {/* Current Packet */}
          {currentPacket && (
            <div style={{ padding: '10px', border: '1px solid var(--cyan)', background: 'rgba(0, 212, 255, 0.04)' }}>
              <span style={labelStyle}>CURRENT PACKET</span>
              <div style={{ ...hudText(12), marginBottom: 4 }}>{currentPacket.name}</div>
              <div style={{ display: 'flex', gap: 12, marginBottom: 8 }}>
                <span style={dimText()}>{currentPacket.subject.toUpperCase()}</span>
                <span style={dimText()}>{currentPacket.packet_type.toUpperCase()}</span>
                <span style={dimText()}>{currentPacket.pages_seen} pages</span>
              </div>
              <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                <span style={dimText()}>COMPLETION</span>
                <input
                  type="range" min={0} max={100} value={completion}
                  onChange={e => setCompletion(+e.target.value)}
                  onMouseUp={() => onUpdateCompletion(completion)}
                  style={{ flex: 1 }}
                />
                <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--cyan)', minWidth: 30 }}>
                  {completion}%
                </span>
              </div>
              {/* Completion bar */}
              <div style={{ height: 3, background: 'rgba(255,255,255,0.08)', marginTop: 4 }}>
                <div style={{ height: '100%', width: `${currentPacket.completion_pct}%`, background: 'var(--green)', transition: 'width 0.5s' }} />
              </div>
            </div>
          )}

          {/* Study Q&A */}
          <div style={{ padding: '10px', border: '1px solid rgba(255,255,255,0.08)' }}>
            <span style={labelStyle}>ASK CORVUS</span>
            <div style={{ display: 'flex', gap: 6 }}>
              <input
                value={question}
                onChange={e => setQuestion(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter' && question) { onStudyAsk(question); setQuestion('') } }}
                placeholder="Ask about your worksheet..."
                style={{ flex: 1, background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.1)', color: 'var(--text)', padding: '5px 8px', fontFamily: 'var(--font-hud)', fontSize: 11 }}
              />
              <button className="hud-btn" onClick={() => { if (question) { onStudyAsk(question); setQuestion('') } }}
                style={{ padding: '4px 10px', fontSize: 9, borderColor: 'var(--cyan)', color: 'var(--cyan)' }}>
                ASK
              </button>
            </div>
          </div>

          {/* Study assist output */}
          {studyAssist && (
            <div style={{ padding: 10, border: '1px solid rgba(0,212,255,0.2)', background: 'rgba(0,212,255,0.03)' }}>
              <span style={labelStyle}>CORVUS ASSIST</span>
              <div style={{ ...hudText(11), lineHeight: 1.6, whiteSpace: 'pre-wrap' }}>{studyAssist}</div>
            </div>
          )}
        </>
      )}

      {tab === 'music' && (
        <>
          {/* Level + status */}
          <div style={{ display: 'flex', gap: 8, alignItems: 'center' }}>
            <span style={dimText()}>LEVEL:</span>
            <div style={{ display: 'flex', gap: 4 }}>
              {MUSIC_LEVELS.map(l => (
                <button key={l} className="hud-btn" onClick={() => onMusicSetLevel(l)}
                  style={{
                    padding: '3px 8px', fontSize: 8, letterSpacing: '0.1em',
                    borderColor: musicStatus?.level === l ? 'var(--cyan)' : 'rgba(255,255,255,0.1)',
                    color: musicStatus?.level === l ? 'var(--cyan)' : 'var(--text-dim)',
                  }}>
                  {l.toUpperCase()}
                </button>
              ))}
            </div>
          </div>

          {/* Profile snapshot */}
          {musicStatus && (musicStatus.weak_concepts.length > 0 || musicStatus.strong_concepts.length > 0) && (
            <div style={{ display: 'flex', gap: 10 }}>
              {musicStatus.weak_concepts.length > 0 && (
                <div style={{ flex: 1, padding: 8, border: '1px solid rgba(255,51,85,0.3)', background: 'rgba(255,51,85,0.04)' }}>
                  <span style={{ ...dimText(8), color: 'var(--red)', letterSpacing: '0.2em', display: 'block', marginBottom: 4 }}>WEAK AREAS</span>
                  {musicStatus.weak_concepts.slice(0, 3).map(c => (
                    <div key={c} style={{ display: 'flex', justifyContent: 'space-between', alignItems: 'center' }}>
                      <span style={dimText(9)}>{c.replace(/_/g, ' ')}</span>
                      <button className="hud-btn" onClick={() => onMusicExercise(c)} style={{ padding: '1px 6px', fontSize: 7, borderColor: 'var(--red)', color: 'var(--red)' }}>
                        PRACTICE
                      </button>
                    </div>
                  ))}
                </div>
              )}
              {musicStatus.strong_concepts.length > 0 && (
                <div style={{ flex: 1, padding: 8, border: '1px solid rgba(0,255,136,0.2)', background: 'rgba(0,255,136,0.03)' }}>
                  <span style={{ ...dimText(8), color: 'var(--green)', letterSpacing: '0.2em', display: 'block', marginBottom: 4 }}>STRENGTHS</span>
                  {musicStatus.strong_concepts.slice(0, 3).map(c => (
                    <div key={c} style={dimText(9)}>{c.replace(/_/g, ' ')}</div>
                  ))}
                </div>
              )}
            </div>
          )}

          {/* Quick actions */}
          <div style={{ display: 'flex', gap: 6, flexWrap: 'wrap' }}>
            <button className="hud-btn" onClick={onAnalyzeSheetMusic}
              style={{ padding: '5px 10px', fontSize: 9, borderColor: 'var(--cyan)', color: 'var(--cyan)' }}>
              📷 ANALYZE SHEET MUSIC
            </button>
            <button className="hud-btn" onClick={() => onMusicExercise('')}
              style={{ padding: '5px 10px', fontSize: 9, borderColor: '#FF6B00', color: '#FF6B00' }}>
              🎯 TARGETED PRACTICE
            </button>
          </div>

          {/* Concept exercises */}
          <div style={{ padding: '8px 10px', border: '1px solid rgba(255,255,255,0.06)' }}>
            <span style={labelStyle}>PRACTICE CONCEPTS</span>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
              {MUSIC_CONCEPTS.map(c => (
                <button key={c} className="hud-btn" onClick={() => onMusicExercise(c)}
                  style={{ padding: '3px 8px', fontSize: 8, letterSpacing: '0.1em' }}>
                  {c.replace(/_/g, ' ')}
                </button>
              ))}
            </div>
          </div>

          {/* Music Q&A */}
          <div style={{ padding: '10px', border: '1px solid rgba(255,255,255,0.08)' }}>
            <span style={labelStyle}>THEORY QUESTION</span>
            <div style={{ display: 'flex', gap: 6 }}>
              <input
                value={question}
                onChange={e => setQuestion(e.target.value)}
                onKeyDown={e => { if (e.key === 'Enter' && question) { onMusicAsk(question); setQuestion('') } }}
                placeholder="What is a secondary dominant? Spell G maj7..."
                style={{ flex: 1, background: 'rgba(255,255,255,0.04)', border: '1px solid rgba(255,255,255,0.1)', color: 'var(--text)', padding: '5px 8px', fontFamily: 'var(--font-hud)', fontSize: 11 }}
              />
              <button className="hud-btn" onClick={() => { if (question) { onMusicAsk(question); setQuestion('') } }}
                style={{ padding: '4px 10px', fontSize: 9, borderColor: 'var(--cyan)', color: 'var(--cyan)' }}>
                ASK
              </button>
            </div>
          </div>

          {/* Result */}
          {musicResult && (
            <div style={{ padding: 12, border: '1px solid rgba(0,212,255,0.2)', background: 'rgba(0,212,255,0.03)', flex: 1, overflowY: 'auto' }}>
              <span style={{ ...dimText(8), letterSpacing: '0.2em', display: 'block', marginBottom: 6, color: 'var(--cyan)' }}>
                {musicResult.question.toUpperCase()}
              </span>
              <div style={{ ...hudText(12), lineHeight: 1.7, whiteSpace: 'pre-wrap' }}>{musicResult.answer}</div>
            </div>
          )}
        </>
      )}
    </div>
  )
}
