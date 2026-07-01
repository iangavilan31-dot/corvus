import { useEffect, useState } from 'react'
import type { CorvusState } from '../../types/corvus'

interface Props {
  state:       CorvusState
  wsConnected: boolean
  cameraOn:    boolean
  sttActive:   boolean
  llmModel:    string
}

function Clock() {
  const [now, setNow] = useState(new Date())
  useEffect(() => {
    const id = setInterval(() => setNow(new Date()), 100)
    return () => clearInterval(id)
  }, [])
  const hh = now.getHours().toString().padStart(2, '0')
  const mm = now.getMinutes().toString().padStart(2, '0')
  const ss = now.getSeconds().toString().padStart(2, '0')
  const ms = Math.floor(now.getMilliseconds() / 10).toString().padStart(2, '0')
  const date = now.toLocaleDateString('en-GB', { day: '2-digit', month: 'short', year: 'numeric' }).toUpperCase()
  return (
    <div className="jt-clock">
      <div className="jt-clock-time">{hh}:{mm}:{ss}<span className="jt-clock-ms">.{ms}</span></div>
      <div className="jt-clock-date">{date}</div>
    </div>
  )
}

const PILL_STATES: Record<CorvusState, string> = {
  idle:       'STANDBY',
  listening:  'LISTENING',
  processing: 'PROCESSING',
  speaking:   'OUTPUT',
  analyzing:  'ANALYZING',
  offline:    'OFFLINE',
}

export function TopBar({ state, wsConnected, cameraOn, sttActive, llmModel }: Props) {
  const stateLabel = PILL_STATES[state] ?? 'STANDBY'
  const online     = state !== 'offline' && wsConnected

  return (
    <div className="jarvis-topbar">
      {/* ── Left: Branding ── */}
      <div className="jt-brand">
        <div className="jt-title">C.O.R.V.U.S.</div>
        <div className="jt-subtitle">COGNITIVE OPERATIONS &amp; REAL-TIME VIGILANCE UNIFIED SYSTEM</div>
        <div className="jt-pills">
          <span className={`jt-pill ${online ? 'pill-on' : 'pill-off'}`}>
            <span className="pill-dot" /> {online ? 'ONLINE' : 'OFFLINE'}
          </span>
          <span className={`jt-pill ${cameraOn ? 'pill-on' : 'pill-dim'}`}>
            <span className="pill-dot" /> VISION
          </span>
          <span className={`jt-pill ${sttActive ? 'pill-on' : 'pill-dim'}`}>
            <span className="pill-dot" /> VOICE
          </span>
          <span className="jt-pill pill-on">
            <span className="pill-dot" /> {llmModel.toUpperCase() || 'LLM'}
          </span>
        </div>
      </div>

      {/* ── Center: State indicator ── */}
      <div className="jt-state">
        <div className={`jt-state-badge state-${state}`}>{stateLabel}</div>
        <div className="jt-state-sub">CORE SYSTEM</div>
      </div>

      {/* ── Right: Clock ── */}
      <Clock />
    </div>
  )
}
