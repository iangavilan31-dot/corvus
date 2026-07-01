import { CognitiveStateData, SystemStats } from '../../types/corvus'

interface Props {
  cognitiveState: CognitiveStateData | null
  systemStats: SystemStats | null
}

const STATE_COLORS: Record<string, string> = {
  focused:     'var(--green)',
  debugging:   'var(--orange)',
  researching: 'var(--blue)',
  fatigued:    'var(--red)',
  meeting:     'var(--cyan)',
  idle:        'rgba(0,212,255,0.4)',
  switching:   'var(--orange)',
}

const STATE_ICONS: Record<string, string> = {
  focused:     '◈',
  debugging:   '⊕',
  researching: '◉',
  fatigued:    '⚠',
  meeting:     '●',
  idle:        '○',
  switching:   '↻',
}

export function CognitiveHUD({ cognitiveState, systemStats }: Props) {
  if (!cognitiveState && !systemStats) return null

  const stateColor = cognitiveState ? (STATE_COLORS[cognitiveState.state] ?? 'var(--cyan)') : 'var(--cyan)'
  const stateIcon = cognitiveState ? (STATE_ICONS[cognitiveState.state] ?? '◈') : '◈'

  return (
    <div style={{
      position: 'absolute',
      top: 50,
      right: 16,
      zIndex: 20,
      display: 'flex',
      flexDirection: 'column',
      gap: 4,
      alignItems: 'flex-end',
    }}>
      {/* Cognitive state */}
      {cognitiveState && (
        <div
          title={cognitiveState.why}
          style={{
            background: 'rgba(0,5,12,0.92)',
            border: `1px solid ${stateColor}`,
            padding: '5px 10px',
            backdropFilter: 'blur(8px)',
            display: 'flex',
            alignItems: 'center',
            gap: 8,
            cursor: 'help',
          }}
        >
          <div style={{
            width: 6, height: 6, borderRadius: '50%',
            background: stateColor,
            boxShadow: `0 0 6px ${stateColor}`,
          }} />
          <span style={{
            fontFamily: 'var(--font-title)',
            fontSize: 9, letterSpacing: '0.15em',
            color: stateColor,
          }}>
            {stateIcon} {cognitiveState.state.toUpperCase()}
          </span>
          <span style={{
            fontFamily: 'var(--font-mono)',
            fontSize: 8, color: 'var(--text-dim)',
          }}>
            {Math.round(cognitiveState.confidence * 100)}%
          </span>
          {!cognitiveState.interrupt_allowed && (
            <span style={{ fontSize: 8, color: 'var(--orange)' }} title="Interruptions suppressed">
              ⊘
            </span>
          )}
        </div>
      )}

      {/* System stats mini-bar */}
      {systemStats && (
        <div style={{
          background: 'rgba(0,5,12,0.85)',
          border: '1px solid var(--border)',
          padding: '4px 8px',
          display: 'flex',
          gap: 8,
          alignItems: 'center',
        }}>
          <StatBar label="CPU" value={systemStats.cpu} warn={85} />
          <StatBar label="RAM" value={systemStats.ram} warn={85} />
          {systemStats.gpu_name && (
            <StatBar label="GPU" value={systemStats.gpu_mem} warn={90} />
          )}
        </div>
      )}
    </div>
  )
}

function StatBar({ label, value, warn }: { label: string; value: number; warn: number }) {
  const color = value > warn ? 'var(--red)' : value > warn * 0.8 ? 'var(--orange)' : 'var(--green)'
  return (
    <div style={{ display: 'flex', flexDirection: 'column', alignItems: 'center', gap: 2 }}>
      <div style={{
        width: 24, height: 3, background: 'rgba(255,255,255,0.08)',
        borderRadius: 2, overflow: 'hidden',
      }}>
        <div style={{
          height: '100%', width: `${value}%`,
          background: color, transition: 'width 2s, background 1s',
        }} />
      </div>
      <span style={{ fontFamily: 'var(--font-mono)', fontSize: 7, color: 'var(--text-dim)' }}>
        {label}
      </span>
    </div>
  )
}
