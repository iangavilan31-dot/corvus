import { useEffect, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { ActionRequestData } from '../../types/corvus'

interface Props {
  request: ActionRequestData | null
  onConfirm: () => void
  onCancel: () => void
}

const LEVEL_COLORS: Record<number, string> = {
  0: 'var(--cyan)',
  1: 'var(--green)',
  2: 'var(--green)',
  3: '#FF6B00',
  4: '#FF6B00',
  5: 'var(--red)',
}

const LEVEL_ICONS: Record<number, string> = {
  0: '👁',
  1: '💡',
  2: '📝',
  3: '⚡',
  4: '🚀',
  5: '⚠️',
}

export function ConfirmationDialog({ request, onConfirm, onCancel }: Props) {
  const [timeLeft, setTimeLeft] = useState(30)

  useEffect(() => {
    if (!request) {
      setTimeLeft(30)
      return
    }
    setTimeLeft(30)
    const t = setInterval(() => {
      setTimeLeft(prev => {
        if (prev <= 1) {
          clearInterval(t)
          return 0
        }
        return prev - 1
      })
    }, 1000)
    return () => clearInterval(t)
  }, [request])

  const color = request ? (LEVEL_COLORS[request.level] ?? '#FF6B00') : '#FF6B00'
  const icon = request ? (LEVEL_ICONS[request.level] ?? '⚡') : '⚡'
  const isSensitive = request?.level === 5

  return (
    <AnimatePresence>
      {request && (
        <motion.div
          initial={{ opacity: 0, scale: 0.92, y: -16 }}
          animate={{ opacity: 1, scale: 1, y: 0 }}
          exit={{ opacity: 0, scale: 0.92, y: -16 }}
          transition={{ duration: 0.2 }}
          style={{
            position: 'absolute',
            top: '50%', left: '50%',
            transform: 'translate(-50%, -50%)',
            zIndex: 70,
            background: 'rgba(0, 5, 12, 0.98)',
            border: `1px solid ${color}`,
            padding: '24px 28px',
            minWidth: 440,
            maxWidth: 560,
            backdropFilter: 'blur(20px)',
            boxShadow: `0 0 40px ${color}30`,
          }}
        >
          {/* Top accent bar */}
          <div style={{
            position: 'absolute', top: 0, left: 0, right: 0, height: 2,
            background: `linear-gradient(90deg, transparent, ${color}, transparent)`,
          }} />

          {/* Header */}
          <div style={{
            display: 'flex', alignItems: 'center', gap: 10, marginBottom: 16,
          }}>
            <span style={{ fontSize: 18 }}>{icon}</span>
            <div>
              <div style={{
                fontFamily: 'var(--font-title)',
                fontSize: 10, letterSpacing: '0.25em',
                color, marginBottom: 2,
              }}>
                {isSensitive ? '⚠ SENSITIVE OPERATION — ' : ''}{request.level_label} ACTION
              </div>
              <div style={{
                fontFamily: 'var(--font-mono)',
                fontSize: 10, color: 'var(--text-dim)',
              }}>
                {request.reversible ? 'REVERSIBLE' : 'IRREVERSIBLE'}
              </div>
            </div>

            {/* Countdown ring */}
            <div style={{ marginLeft: 'auto', position: 'relative', width: 36, height: 36 }}>
              <svg width="36" height="36" style={{ transform: 'rotate(-90deg)' }}>
                <circle cx="18" cy="18" r="14" fill="none" stroke="rgba(255,255,255,0.1)" strokeWidth="2" />
                <circle
                  cx="18" cy="18" r="14"
                  fill="none"
                  stroke={timeLeft <= 5 ? 'var(--red)' : color}
                  strokeWidth="2"
                  strokeDasharray={`${2 * Math.PI * 14}`}
                  strokeDashoffset={`${2 * Math.PI * 14 * (1 - timeLeft / 30)}`}
                  style={{ transition: 'stroke-dashoffset 1s linear' }}
                />
              </svg>
              <span style={{
                position: 'absolute', top: '50%', left: '50%',
                transform: 'translate(-50%, -50%)',
                fontFamily: 'var(--font-mono)',
                fontSize: 10,
                color: timeLeft <= 5 ? 'var(--red)' : color,
              }}>
                {timeLeft}
              </span>
            </div>
          </div>

          {/* Action description */}
          <div style={{
            fontFamily: 'var(--font-hud)',
            fontSize: 15, color: 'var(--text)',
            lineHeight: 1.5, marginBottom: 6,
          }}>
            {request.description}
          </div>

          <div style={{
            fontFamily: 'var(--font-mono)',
            fontSize: 9, color: 'var(--text-dim)',
            marginBottom: 20,
          }}>
            {request.action_type.replace(/_/g, ' ').toUpperCase()}
          </div>

          {/* Buttons */}
          <div style={{ display: 'flex', gap: 10 }}>
            <button
              className="hud-btn"
              onClick={onConfirm}
              style={{
                flex: 1, padding: '10px',
                borderColor: color, color,
                background: `${color}15`,
                fontSize: 12, letterSpacing: '0.15em',
              }}
            >
              ✓ CONFIRM
            </button>
            <button
              className="hud-btn danger"
              onClick={onCancel}
              style={{ padding: '10px 20px', fontSize: 12 }}
            >
              ✗ CANCEL
            </button>
          </div>

          <div style={{
            marginTop: 12, fontFamily: 'var(--font-mono)',
            fontSize: 9, color: 'var(--text-dim)', textAlign: 'center',
          }}>
            Say "confirm" to proceed · Say "cancel" to abort · Auto-cancels in {timeLeft}s
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}
