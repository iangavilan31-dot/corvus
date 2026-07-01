import { useState } from 'react'
import { StyleUpdate, StyleResult } from '../../types/corvus'

interface Props {
  styleUpdate: StyleUpdate | null
  lastResult: StyleResult | null
  onIngestText: (text: string) => void
  onIngestDoc: (url: string) => void
  onHumanize: (text: string, context?: string) => void
  onGenerate: (topic: string, length: string) => void
  onClear: () => void
}

type WritingTab = 'train' | 'rewrite' | 'generate'

export function WritingPanel({
  styleUpdate, lastResult,
  onIngestText, onIngestDoc, onHumanize, onGenerate, onClear,
}: Props) {
  const [tab, setTab] = useState<WritingTab>('rewrite')
  const [trainText, setTrainText] = useState('')
  const [docUrl, setDocUrl] = useState('')
  const [rewriteText, setRewriteText] = useState('')
  const [topic, setTopic] = useState('')
  const [length, setLength] = useState('medium')
  const [copied, setCopied] = useState(false)

  const copyResult = () => {
    if (lastResult?.rewritten) {
      navigator.clipboard.writeText(lastResult.rewritten)
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    }
  }

  const riskColor = (score: number) =>
    score > 60 ? 'var(--red)' : score > 30 ? 'var(--orange)' : 'var(--green)'

  return (
    <div style={{ height: '100%', display: 'flex', flexDirection: 'column', gap: 8 }}>
      {/* Style status */}
      <div style={{
        fontFamily: 'var(--font-mono)', fontSize: 9,
        color: 'var(--text-dim)', padding: '4px 0',
        borderBottom: '1px solid var(--border)',
      }}>
        {styleUpdate?.status ?? 'No style profile loaded yet'}
      </div>

      {/* Tabs */}
      <div style={{ display: 'flex', gap: 0 }}>
        {(['train', 'rewrite', 'generate'] as WritingTab[]).map(t => (
          <button
            key={t}
            onClick={() => setTab(t)}
            style={{
              flex: 1, background: tab === t ? 'var(--cyan-dim)' : 'transparent',
              border: 'none',
              borderBottom: `2px solid ${tab === t ? 'var(--cyan)' : 'transparent'}`,
              color: tab === t ? 'var(--cyan)' : 'var(--text-dim)',
              fontFamily: 'var(--font-title)', fontSize: 8,
              letterSpacing: '0.1em', padding: '6px 4px',
              cursor: 'pointer', textTransform: 'uppercase',
            }}
          >
            {t === 'train' ? '◐ TRAIN' : t === 'rewrite' ? '◈ REWRITE' : '✦ GENERATE'}
          </button>
        ))}
      </div>

      {/* Train tab */}
      {tab === 'train' && (
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 8 }}>
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 9, color: 'var(--text-dim)' }}>
            Add Google Doc or paste your writing to train CORVUS on your voice
          </div>
          <div style={{ display: 'flex', gap: 4 }}>
            <input
              style={{
                flex: 1, background: 'rgba(0,18,30,0.8)',
                border: '1px solid var(--border)', color: 'var(--text)',
                fontFamily: 'var(--font-mono)', fontSize: 10, padding: '5px 8px', outline: 'none',
              }}
              placeholder="Google Doc URL or ID"
              value={docUrl}
              onChange={e => setDocUrl(e.target.value)}
            />
            <button
              className="hud-btn"
              style={{ fontSize: 8, padding: '5px 10px' }}
              onClick={() => { onIngestDoc(docUrl); setDocUrl('') }}
            >
              FETCH
            </button>
          </div>
          <textarea
            style={{
              flex: 1, background: 'rgba(0,18,30,0.8)',
              border: '1px solid var(--border)', color: 'var(--text)',
              fontFamily: 'var(--font-mono)', fontSize: 10, padding: '8px',
              outline: 'none', resize: 'none',
            }}
            placeholder="Or paste your writing samples here..."
            value={trainText}
            onChange={e => setTrainText(e.target.value)}
          />
          <button
            className="hud-btn"
            style={{ fontSize: 9 }}
            onClick={() => { onIngestText(trainText); setTrainText('') }}
            disabled={!trainText.trim()}
          >
            ◈ ADD SAMPLES
          </button>
        </div>
      )}

      {/* Rewrite tab */}
      {tab === 'rewrite' && (
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 8, overflow: 'auto' }}>
          <textarea
            style={{
              height: 100, background: 'rgba(0,18,30,0.8)',
              border: '1px solid var(--border)', color: 'var(--text)',
              fontFamily: 'var(--font-mono)', fontSize: 10, padding: '8px',
              outline: 'none', resize: 'none',
            }}
            placeholder="Paste AI-generated text to humanize in your voice..."
            value={rewriteText}
            onChange={e => setRewriteText(e.target.value)}
          />
          <button
            className="hud-btn"
            style={{ fontSize: 9 }}
            onClick={() => onHumanize(rewriteText)}
            disabled={!rewriteText.trim()}
          >
            ⚡ HUMANIZE IN MY VOICE
          </button>

          {lastResult && (
            <div style={{ flex: 1, overflow: 'auto' }}>
              {/* Detectability score */}
              {lastResult.analysis && (
                <div style={{
                  padding: '6px 8px', marginBottom: 8,
                  background: 'rgba(0,18,30,0.8)',
                  border: `1px solid ${riskColor(lastResult.analysis.risk_score)}`,
                }}>
                  <div style={{
                    fontFamily: 'var(--font-title)', fontSize: 9,
                    color: riskColor(lastResult.analysis.risk_score),
                    letterSpacing: '0.15em', marginBottom: 4,
                  }}>
                    AI DETECTION RISK: {lastResult.analysis.assessment}
                    <span style={{ marginLeft: 8, fontFamily: 'var(--font-mono)' }}>
                      {lastResult.analysis.risk_score}%
                    </span>
                  </div>
                  {lastResult.analysis.ai_tells_found.length > 0 && (
                    <div style={{ fontFamily: 'var(--font-mono)', fontSize: 8, color: 'var(--text-dim)' }}>
                      Tells found: {lastResult.analysis.ai_tells_found.join(', ')}
                    </div>
                  )}
                </div>
              )}

              {/* Result */}
              <div style={{ fontFamily: 'var(--font-mono)', fontSize: 9, color: 'var(--text-dim)', marginBottom: 4 }}>
                REWRITTEN OUTPUT
              </div>
              <div style={{
                fontFamily: 'var(--font-mono)', fontSize: 10,
                color: 'var(--text)', lineHeight: 1.6,
                whiteSpace: 'pre-wrap', marginBottom: 8,
              }}>
                {lastResult.rewritten}
              </div>
              <div style={{ display: 'flex', gap: 6 }}>
                <button className="hud-btn" style={{ fontSize: 8 }} onClick={copyResult}>
                  {copied ? '✓ COPIED' : '◈ COPY'}
                </button>
                <button className="hud-btn danger" style={{ fontSize: 8 }} onClick={onClear}>
                  CLEAR
                </button>
              </div>
            </div>
          )}
        </div>
      )}

      {/* Generate tab */}
      {tab === 'generate' && (
        <div style={{ flex: 1, display: 'flex', flexDirection: 'column', gap: 8, overflow: 'auto' }}>
          <textarea
            style={{
              height: 60, background: 'rgba(0,18,30,0.8)',
              border: '1px solid var(--border)', color: 'var(--text)',
              fontFamily: 'var(--font-mono)', fontSize: 10, padding: '8px',
              outline: 'none', resize: 'none',
            }}
            placeholder="What should I write about?"
            value={topic}
            onChange={e => setTopic(e.target.value)}
          />
          <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 9, color: 'var(--text-dim)' }}>LENGTH:</span>
            {(['short', 'medium', 'long'] as const).map(l => (
              <button
                key={l}
                onClick={() => setLength(l)}
                style={{
                  background: length === l ? 'var(--cyan-dim)' : 'transparent',
                  border: `1px solid ${length === l ? 'var(--cyan)' : 'var(--border)'}`,
                  color: length === l ? 'var(--cyan)' : 'var(--text-dim)',
                  fontFamily: 'var(--font-mono)', fontSize: 8,
                  padding: '3px 8px', cursor: 'pointer', letterSpacing: '0.1em',
                }}
              >
                {l.toUpperCase()}
              </button>
            ))}
          </div>
          <button
            className="hud-btn"
            style={{ fontSize: 9 }}
            onClick={() => onGenerate(topic, length)}
            disabled={!topic.trim()}
          >
            ✦ WRITE IN MY VOICE
          </button>

          {lastResult && (
            <div style={{ flex: 1, overflow: 'auto' }}>
              {lastResult.analysis && (
                <div style={{
                  padding: '4px 8px', marginBottom: 8,
                  border: `1px solid ${riskColor(lastResult.analysis.risk_score)}`,
                  fontFamily: 'var(--font-title)', fontSize: 9,
                  color: riskColor(lastResult.analysis.risk_score),
                  letterSpacing: '0.1em',
                }}>
                  DETECTION RISK: {lastResult.analysis.assessment} ({lastResult.analysis.risk_score}%)
                </div>
              )}
              <div style={{
                fontFamily: 'var(--font-mono)', fontSize: 10,
                color: 'var(--text)', lineHeight: 1.7,
                whiteSpace: 'pre-wrap', marginBottom: 8,
              }}>
                {lastResult.rewritten}
              </div>
              <div style={{ display: 'flex', gap: 6 }}>
                <button className="hud-btn" style={{ fontSize: 8 }} onClick={() => {
                  navigator.clipboard.writeText(lastResult.rewritten)
                  setCopied(true)
                  setTimeout(() => setCopied(false), 2000)
                }}>
                  {copied ? '✓ COPIED' : '◈ COPY'}
                </button>
                <button className="hud-btn danger" style={{ fontSize: 8 }} onClick={onClear}>
                  CLEAR
                </button>
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
