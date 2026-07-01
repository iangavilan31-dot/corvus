import { useState, useEffect, useCallback } from 'react'

interface MonitorInfo {
  index: number
  width: number
  height: number
  left: number
  top: number
  primary: boolean
  calibrated?: boolean
}

interface AirMouseState {
  enabled: boolean
  active_monitor: number
  mode: string
  cursor_x: number
  cursor_y: number
  fingertip_x: number
  fingertip_y: number
  gesture: string
  confidence: number
  is_pinching: boolean
  is_dragging: boolean
  is_scrolling: boolean
  click_progress: number
  calibrating: boolean
  calib_step: number
  calib_corner: string
  last_action: string
  monitors: MonitorInfo[]
}

interface Props {
  send: (msg: object) => void
}

const GESTURE_MAP = [
  { gesture: 'point', icon: '☝', action: 'Cursor move', color: '#00D4FF' },
  { gesture: 'pinch', icon: '🤌', action: 'Click / Drag', color: '#00FF88' },
  { gesture: 'peace', icon: '✌', action: 'Scroll', color: '#A855F7' },
  { gesture: 'open_palm', icon: '✋', action: 'Wake HUD', color: '#00D4FF' },
  { gesture: 'fist', icon: '✊', action: 'Sleep HUD', color: '#FF6B00' },
]

const CALIB_CORNERS = ['top-left', 'top-right', 'bottom-right', 'bottom-left']
const CALIB_POSITIONS: Record<string, { top: string; left: string }> = {
  'top-left':     { top: '8%',  left: '8%' },
  'top-right':    { top: '8%',  left: '84%' },
  'bottom-right': { top: '84%', left: '84%' },
  'bottom-left':  { top: '84%', left: '8%' },
}

const cell: React.CSSProperties = {
  fontFamily: 'var(--font-mono)',
  fontSize: 10,
  color: 'var(--text-dim)',
  padding: '4px 0',
  borderBottom: '1px solid rgba(0,212,255,0.06)',
}

export default function AirMousePanel({ send }: Props) {
  const [airState, setAirState] = useState<AirMouseState | null>(null)
  const [monitors, setMonitors] = useState<MonitorInfo[]>([])
  const [sensitivity, setSensitivity] = useState({
    smoothing: 0.25,
    dwellMs: 200,
    deadZone: 0.015,
    velocityCap: 0.35,
  })
  const [activeMonitor, setActiveMonitor] = useState(0)
  const [showCalibWizard, setShowCalibWizard] = useState(false)
  const [calibStep, setCalibStep] = useState(0)
  const [calibMonitor, setCalibMonitor] = useState(0)
  const [blink, setBlink] = useState(true)

  useEffect(() => {
    send({ type: 'air_mouse_monitors' })
  }, [])

  useEffect(() => {
    const handler = (e: Event) => {
      const msg = (e as CustomEvent).detail
      if (msg.type === 'air_mouse_state') {
        setAirState(msg.data)
        if (msg.data.monitors?.length) setMonitors(msg.data.monitors)
        if (msg.data.calibrating) {
          setCalibStep(msg.data.calib_step)
          setShowCalibWizard(true)
        } else if (showCalibWizard && !msg.data.calibrating) {
          setShowCalibWizard(false)
        }
      }
      if (msg.type === 'air_mouse_monitors_info') {
        setMonitors(msg.data.monitors ?? [])
      }
    }
    window.addEventListener('corvus_ws', handler)
    return () => window.removeEventListener('corvus_ws', handler)
  }, [showCalibWizard])

  // Blink for calibration targets
  useEffect(() => {
    if (!showCalibWizard) return
    const t = setInterval(() => setBlink(b => !b), 500)
    return () => clearInterval(t)
  }, [showCalibWizard])

  const enable = () => send({ type: 'air_mouse_enable', data: { enabled: true } })
  const disable = () => send({ type: 'air_mouse_enable', data: { enabled: false } })
  const cancel = () => send({ type: 'air_mouse_cancel' })

  const startCalib = (monIdx: number) => {
    setCalibMonitor(monIdx)
    setCalibStep(0)
    setShowCalibWizard(true)
    send({ type: 'air_mouse_calibrate_start', data: { monitor: monIdx } })
  }

  const selectMonitor = (idx: number) => {
    setActiveMonitor(idx)
    send({ type: 'air_mouse_monitor', data: { monitor: idx } })
  }

  const modeColor = (mode: string) => {
    if (mode === 'cursor') return '#00D4FF'
    if (mode === 'scroll') return '#A855F7'
    return '#FF6B00'
  }

  const enabled = airState?.enabled ?? false
  const currentCorner = CALIB_CORNERS[calibStep] ?? ''
  const cornerPos = CALIB_POSITIONS[currentCorner]

  return (
    <div style={{ height: '100%', overflowY: 'auto', padding: '0 0 12px' }}>

      {/* ── Enable / Disable ── */}
      <div style={{ display: 'flex', gap: 6, marginBottom: 12, alignItems: 'center' }}>
        <div style={{
          width: 8, height: 8, borderRadius: '50%',
          background: enabled ? '#00FF88' : 'rgba(255,255,255,0.15)',
          boxShadow: enabled ? '0 0 8px #00FF88' : 'none',
          flexShrink: 0,
        }} />
        <span style={{ fontFamily: 'var(--font-title)', fontSize: 9, letterSpacing: '0.15em', color: enabled ? '#00FF88' : 'var(--text-dim)', flex: 1 }}>
          AIR MOUSE {enabled ? 'ACTIVE' : 'OFFLINE'}
        </span>
        {enabled ? (
          <button className="hud-btn danger" style={{ fontSize: 9, padding: '4px 10px' }} onClick={disable}>DISABLE</button>
        ) : (
          <button className="hud-btn" style={{ fontSize: 9, padding: '4px 10px' }} onClick={enable}>ENABLE</button>
        )}
        {enabled && (
          <button className="hud-btn" style={{ fontSize: 9, padding: '4px 8px', borderColor: '#FF6B00', color: '#FF6B00' }} onClick={cancel}>
            ✕ CANCEL
          </button>
        )}
      </div>

      {/* ── Live Status ── */}
      {enabled && airState && (
        <div style={{
          background: 'rgba(0,18,30,0.7)',
          border: `1px solid ${modeColor(airState.mode)}`,
          padding: '8px 10px',
          marginBottom: 12,
          position: 'relative',
        }}>
          <div style={{ fontFamily: 'var(--font-title)', fontSize: 8, letterSpacing: '0.15em', color: modeColor(airState.mode), marginBottom: 6 }}>
            ◉ LIVE STATE
          </div>
          <div style={{ display: 'grid', gridTemplateColumns: '1fr 1fr', gap: '3px 12px' }}>
            {[
              ['MODE', airState.mode.toUpperCase()],
              ['GESTURE', airState.gesture || '—'],
              ['CONFIDENCE', `${Math.round(airState.confidence * 100)}%`],
              ['CURSOR', `${airState.cursor_x}, ${airState.cursor_y}`],
              ['PINCHING', airState.is_pinching ? 'YES' : 'NO'],
              ['DRAGGING', airState.is_dragging ? 'YES' : 'NO'],
              ['SCROLLING', airState.is_scrolling ? 'YES' : 'NO'],
              ['LAST', airState.last_action || '—'],
            ].map(([k, v]) => (
              <div key={k} style={{ display: 'flex', justifyContent: 'space-between', ...cell }}>
                <span style={{ color: 'var(--text-dim)' }}>{k}</span>
                <span style={{ color: 'var(--cyan)' }}>{v}</span>
              </div>
            ))}
          </div>
          {airState.is_pinching && (
            <div style={{ marginTop: 8 }}>
              <div style={{ fontFamily: 'var(--font-mono)', fontSize: 8, color: 'var(--text-dim)', marginBottom: 3 }}>
                CLICK DWELL
              </div>
              <div style={{ height: 3, background: 'rgba(0,212,255,0.12)', position: 'relative' }}>
                <div style={{
                  position: 'absolute', left: 0, top: 0, height: '100%',
                  width: `${airState.click_progress * 100}%`,
                  background: '#00FF88',
                  boxShadow: '0 0 6px #00FF88',
                  transition: 'width 0.05s linear',
                }} />
              </div>
            </div>
          )}
        </div>
      )}

      {/* ── Calibration Wizard ── */}
      {showCalibWizard && (
        <div style={{
          border: '1px solid #FF6B00',
          background: 'rgba(255,107,0,0.06)',
          padding: '10px',
          marginBottom: 12,
          position: 'relative',
        }}>
          <div style={{ fontFamily: 'var(--font-title)', fontSize: 9, letterSpacing: '0.15em', color: '#FF6B00', marginBottom: 8 }}>
            ◉ CALIBRATION — MONITOR {calibMonitor}
          </div>
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text)', marginBottom: 8 }}>
            Step {calibStep + 1} / 4: Point at <span style={{ color: '#FF6B00', fontWeight: 700 }}>{currentCorner}</span> corner and <span style={{ color: '#00FF88' }}>pinch</span>
          </div>

          {/* Visual corner diagram */}
          <div style={{
            position: 'relative',
            height: 80,
            background: 'rgba(0,0,0,0.4)',
            border: '1px solid rgba(255,107,0,0.3)',
            marginBottom: 8,
          }}>
            <div style={{ position: 'absolute', inset: 0, fontFamily: 'var(--font-mono)', fontSize: 8, color: 'rgba(255,107,0,0.4)', display: 'flex', alignItems: 'center', justifyContent: 'center' }}>
              MONITOR {calibMonitor}
            </div>
            {CALIB_CORNERS.map((corner, i) => {
              const pos = CALIB_POSITIONS[corner]
              const isDone = i < calibStep
              const isCurrent = i === calibStep
              return (
                <div key={corner} style={{
                  position: 'absolute',
                  top: pos.top, left: pos.left,
                  width: 10, height: 10,
                  border: `2px solid ${isDone ? '#00FF88' : isCurrent ? '#FF6B00' : 'rgba(255,255,255,0.2)'}`,
                  borderRadius: '50%',
                  background: isDone ? 'rgba(0,255,136,0.3)' : isCurrent ? (blink ? 'rgba(255,107,0,0.5)' : 'transparent') : 'transparent',
                  boxShadow: isCurrent && blink ? '0 0 10px #FF6B00' : 'none',
                  transform: 'translate(-50%, -50%)',
                  transition: 'all 0.1s',
                }} />
              )
            })}
          </div>

          <div style={{ display: 'flex', gap: 6 }}>
            <button
              className="hud-btn"
              style={{ flex: 1, fontSize: 9, borderColor: '#FF6B00', color: '#FF6B00' }}
              onClick={() => { setShowCalibWizard(false); send({ type: 'air_mouse_cancel' }) }}
            >
              CANCEL CALIBRATION
            </button>
          </div>
        </div>
      )}

      {/* ── Monitor List ── */}
      <div style={{ marginBottom: 12 }}>
        <div style={{ fontFamily: 'var(--font-title)', fontSize: 8, letterSpacing: '0.15em', color: 'var(--text-dim)', marginBottom: 6 }}>
          MONITORS
        </div>
        {(monitors.length ? monitors : airState?.monitors ?? []).map((m) => (
          <div key={m.index} style={{
            display: 'flex', alignItems: 'center', gap: 8,
            padding: '6px 8px',
            background: activeMonitor === m.index ? 'rgba(0,212,255,0.06)' : 'transparent',
            border: `1px solid ${activeMonitor === m.index ? 'var(--cyan)' : 'var(--border)'}`,
            marginBottom: 4,
            cursor: 'pointer',
          }} onClick={() => selectMonitor(m.index)}>
            <div style={{
              width: 6, height: 6, borderRadius: '50%',
              background: m.primary ? 'var(--cyan)' : 'var(--text-dim)',
            }} />
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text)', flex: 1 }}>
              MON {m.index} · {m.width}×{m.height}
              {m.primary && <span style={{ color: 'var(--cyan)', marginLeft: 6 }}>PRIMARY</span>}
            </span>
            <span style={{
              fontFamily: 'var(--font-mono)', fontSize: 8,
              color: m.calibrated ? '#00FF88' : 'rgba(255,255,255,0.2)',
            }}>
              {m.calibrated ? '✓ CAL' : 'UNCAL'}
            </span>
            <button
              className="hud-btn"
              style={{ fontSize: 8, padding: '3px 8px' }}
              onClick={(e) => { e.stopPropagation(); startCalib(m.index) }}
            >
              CALIB
            </button>
          </div>
        ))}
        {monitors.length === 0 && !airState?.monitors?.length && (
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text-dim)' }}>
            Enable air mouse to detect monitors
          </div>
        )}
      </div>

      {/* ── Gesture Map ── */}
      <div style={{ marginBottom: 12 }}>
        <div style={{ fontFamily: 'var(--font-title)', fontSize: 8, letterSpacing: '0.15em', color: 'var(--text-dim)', marginBottom: 6 }}>
          GESTURE MAP
        </div>
        {GESTURE_MAP.map(({ gesture, icon, action, color }) => (
          <div key={gesture} style={{
            display: 'flex', alignItems: 'center', gap: 10,
            padding: '5px 0',
            borderBottom: '1px solid rgba(0,212,255,0.06)',
          }}>
            <span style={{ fontSize: 14, width: 20 }}>{icon}</span>
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 9, color, width: 52 }}>{gesture}</span>
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text)' }}>{action}</span>
            {airState?.gesture === gesture && (
              <span style={{
                marginLeft: 'auto',
                fontFamily: 'var(--font-mono)', fontSize: 8,
                color, background: `${color}22`,
                padding: '1px 6px', border: `1px solid ${color}`,
              }}>ACTIVE</span>
            )}
          </div>
        ))}
      </div>

      {/* ── Sensitivity Controls ── */}
      <div style={{ marginBottom: 12 }}>
        <div style={{ fontFamily: 'var(--font-title)', fontSize: 8, letterSpacing: '0.15em', color: 'var(--text-dim)', marginBottom: 8 }}>
          SENSITIVITY
        </div>

        {([
          { key: 'smoothing', label: 'EMA SMOOTH', min: 0.05, max: 0.95, step: 0.05, fmt: (v: number) => v.toFixed(2), tip: 'lower = smoother' },
          { key: 'dwellMs',   label: 'CLICK DWELL', min: 50,   max: 600,  step: 25,   fmt: (v: number) => `${v}ms`,    tip: 'hold time for click' },
          { key: 'deadZone',  label: 'DEAD ZONE',   min: 0.005,max: 0.06, step: 0.005,fmt: (v: number) => v.toFixed(3), tip: 'jitter filter radius' },
          { key: 'velocityCap', label: 'VEL CAP',  min: 0.1,  max: 0.8,  step: 0.05, fmt: (v: number) => v.toFixed(2), tip: 'above = discarded' },
        ] as const).map(({ key, label, min, max, step, fmt, tip }) => (
          <div key={key} style={{ marginBottom: 10 }}>
            <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 4 }}>
              <span style={{ fontFamily: 'var(--font-mono)', fontSize: 9, color: 'var(--text-dim)' }}>{label}</span>
              <span style={{ fontFamily: 'var(--font-mono)', fontSize: 9, color: 'var(--cyan)' }}>
                {fmt(sensitivity[key as keyof typeof sensitivity] as number)}
              </span>
            </div>
            <input
              type="range"
              min={min} max={max} step={step}
              value={sensitivity[key as keyof typeof sensitivity]}
              onChange={e => setSensitivity(s => ({ ...s, [key]: parseFloat(e.target.value) }))}
              style={{ width: '100%', accentColor: 'var(--cyan)', cursor: 'pointer' }}
            />
            <div style={{ fontFamily: 'var(--font-mono)', fontSize: 8, color: 'rgba(0,212,255,0.3)', marginTop: 2 }}>{tip}</div>
          </div>
        ))}

        <button
          className="hud-btn"
          style={{ width: '100%', fontSize: 9, marginTop: 4 }}
          onClick={() => send({
            type: 'air_mouse_sensitivity',
            data: sensitivity,
          })}
        >
          APPLY SENSITIVITY
        </button>
      </div>

      {/* ── Voice Commands ── */}
      <div>
        <div style={{ fontFamily: 'var(--font-title)', fontSize: 8, letterSpacing: '0.15em', color: 'var(--text-dim)', marginBottom: 6 }}>
          VOICE COMMANDS
        </div>
        {[
          '"enable air mouse"',
          '"disable air mouse"',
          '"start spatial control"',
          '"stop hand control"',
          '"CORVUS cancel"',
          '"turn off hand tracking"',
        ].map(cmd => (
          <div key={cmd} style={{ fontFamily: 'var(--font-mono)', fontSize: 9, color: 'var(--text-dim)', padding: '3px 0', borderBottom: '1px solid rgba(0,212,255,0.04)' }}>
            {cmd}
          </div>
        ))}
      </div>
    </div>
  )
}
