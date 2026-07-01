import { PostureState } from '../../types/corvus'

interface Props {
  posture: PostureState | null
}

const SCORE_COLOR = (score: number) =>
  score >= 75 ? 'var(--green)' : score >= 50 ? 'var(--orange)' : 'var(--red)'

export function PostureHUD({ posture }: Props) {
  if (!posture) return null

  const color = SCORE_COLOR(posture.score)
  const fatigueColor = posture.fatigue_label === 'ALERT' ? 'var(--green)' :
    posture.fatigue_label === 'TIRED' ? 'var(--orange)' : 'var(--red)'

  return (
    <div style={{
      position: 'absolute',
      bottom: 210,
      right: 16,
      zIndex: 20,
      background: 'rgba(0,5,12,0.92)',
      border: `1px solid ${color}`,
      padding: '8px 12px',
      minWidth: 140,
      backdropFilter: 'blur(8px)',
      boxShadow: `0 0 16px ${color}22`,
    }}>
      <div style={{
        fontFamily: 'var(--font-title)',
        fontSize: 9, letterSpacing: '0.15em',
        color, marginBottom: 6,
      }}>
        ◉ POSTURE · {posture.posture_label}
      </div>

      {/* Score bar */}
      <div style={{ marginBottom: 6 }}>
        <div style={{
          height: 3, background: 'rgba(255,255,255,0.08)',
          borderRadius: 2, overflow: 'hidden',
        }}>
          <div style={{
            height: '100%', width: `${posture.score}%`,
            background: color, transition: 'width 1s, background 1s',
          }} />
        </div>
        <div style={{
          fontFamily: 'var(--font-mono)', fontSize: 9,
          color, textAlign: 'right', marginTop: 2,
        }}>{posture.score}%</div>
      </div>

      {/* Fatigue */}
      <div style={{
        display: 'flex', justifyContent: 'space-between',
        fontFamily: 'var(--font-mono)', fontSize: 9, marginBottom: 4,
      }}>
        <span style={{ color: 'var(--text-dim)' }}>FATIGUE</span>
        <span style={{ color: fatigueColor }}>{posture.fatigue_label}</span>
      </div>

      {/* Blink rate */}
      <div style={{
        display: 'flex', justifyContent: 'space-between',
        fontFamily: 'var(--font-mono)', fontSize: 9, marginBottom: 4,
      }}>
        <span style={{ color: 'var(--text-dim)' }}>BLINK/MIN</span>
        <span style={{ color: posture.blink_rate < 10 ? 'var(--orange)' : 'var(--text)' }}>
          {posture.blink_rate.toFixed(0)}
        </span>
      </div>

      {/* Shoulder angle */}
      {posture.shoulder_angle > 5 && (
        <div style={{
          display: 'flex', justifyContent: 'space-between',
          fontFamily: 'var(--font-mono)', fontSize: 9, marginBottom: 4,
        }}>
          <span style={{ color: 'var(--text-dim)' }}>SHOULDER</span>
          <span style={{ color: posture.shoulder_angle > 15 ? 'var(--orange)' : 'var(--text)' }}>
            {posture.shoulder_angle.toFixed(0)}°
          </span>
        </div>
      )}

      {posture.eye_strain_risk && (
        <div style={{
          marginTop: 4,
          fontFamily: 'var(--font-mono)', fontSize: 8,
          color: 'var(--orange)', textAlign: 'center',
        }}>
          ⚠ EYE STRAIN RISK
        </div>
      )}
    </div>
  )
}
