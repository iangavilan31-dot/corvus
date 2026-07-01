import { KeyboardEvent, useRef } from 'react'
import type { ConversationMessage } from '../../types/corvus'

interface Props {
  state:          string
  lastResponse:   ConversationMessage | undefined
  transcript:     string
  input:          string
  menuOpen:       boolean
  handHudEnabled: boolean
  onInput:        (v: string) => void
  onSend:         () => void
  onWake:         () => void
  onSleep:        () => void
  onScan:         () => void
  onPanels:       () => void
  onToggleHands:  () => void
}

const STATE_LABEL: Record<string, string> = {
  idle:       'STANDBY',
  listening:  'VOICE ACTIVE',
  processing: 'PROCESSING',
  speaking:   'TRANSMITTING',
  analyzing:  'ANALYZING',
  offline:    'OFFLINE',
}

const STATE_COLOR: Record<string, string> = {
  idle:       '#00D4FF',
  listening:  '#00FF88',
  processing: '#FF9500',
  speaking:   '#FF9500',
  analyzing:  '#4488FF',
  offline:    '#FF3355',
}

export function ObjectiveBar({
  state, lastResponse, transcript, input, menuOpen, handHudEnabled,
  onInput, onSend, onWake, onSleep, onScan, onPanels, onToggleHands,
}: Props) {
  const inputRef = useRef<HTMLInputElement>(null)
  const color    = STATE_COLOR[state] ?? '#00D4FF'
  const label    = STATE_LABEL[state] ?? 'STANDBY'

  const isListening  = state === 'listening'
  const isSpeaking   = state === 'speaking' || state === 'processing'

  const handleKey = (e: KeyboardEvent<HTMLInputElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) { e.preventDefault(); onSend() }
  }

  const displayText = isSpeaking && lastResponse
    ? lastResponse.content
    : transcript || null

  return (
    <div className="jarvis-objbar">
      {/* ── Left: Status indicator ── */}
      <div className="ob-status">
        <div className="ob-status-dot" style={{ background: color, boxShadow: `0 0 8px ${color}` }} />
        <div className="ob-status-lines">
          <div className="ob-status-label" style={{ color }}>{label}</div>
          <div className="ob-status-sub">NEURAL LINK {state === 'offline' ? 'DOWN' : 'STABLE'}</div>
        </div>
      </div>

      {/* ── Center: Live transcript / response + input ── */}
      <div className="ob-center">
        {displayText && (
          <div className={`ob-live-text ${isSpeaking ? 'ob-response' : 'ob-transcript'}`}>
            <span className="ob-live-prefix">{isSpeaking ? 'CORVUS ›' : '› '}</span>
            {displayText}
          </div>
        )}
        <div className="ob-input-row">
          <input
            ref={inputRef}
            className="ob-input"
            placeholder={isListening ? 'LISTENING...' : 'enter command...'}
            value={input}
            onChange={e => onInput(e.target.value)}
            onKeyDown={handleKey}
            autoFocus
          />
          {input && (
            <button className="ob-send" onClick={onSend}>SEND</button>
          )}
        </div>
      </div>

      {/* ── Right: Action buttons ── */}
      <div className="ob-actions">
        <button
          className={`ob-btn ${isListening ? 'ob-btn-active' : ''}`}
          style={isListening ? { borderColor: '#00FF88', color: '#00FF88' } : {}}
          onClick={onWake}
        >WAKE</button>
        <button className="ob-btn" onClick={onSleep}>SLEEP</button>
        <button className="ob-btn" onClick={onScan}>SCAN</button>
        <button
          className={`ob-btn ${menuOpen ? 'ob-btn-active' : ''}`}
          onClick={onPanels}
        >PANELS</button>
        <button
          className={`ob-btn ${handHudEnabled ? 'ob-btn-active' : ''}`}
          onClick={onToggleHands}
          title="Toggle hand tracking overlay"
        >HANDS</button>
      </div>
    </div>
  )
}
