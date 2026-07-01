import { useEffect, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'

interface Props {
  request: { reason: string } | null
  boostActive: boolean
  secondsRemaining: number
  onApprove: () => void
  onDeny: () => void
  onRevoke: () => void
}

export function BoostDialog({
  request, boostActive, secondsRemaining, onApprove, onDeny, onRevoke,
}: Props) {
  const [pulse, setPulse] = useState(false)

  useEffect(() => {
    if (!boostActive) return
    const t = setInterval(() => setPulse(p => !p), 1000)
    return () => clearInterval(t)
  }, [boostActive])

  const minutes = Math.floor(secondsRemaining / 60)
  const seconds = secondsRemaining % 60
  const countdown = `${minutes}:${String(seconds).padStart(2, '0')}`
  const isWarning = boostActive && secondsRemaining <= 60

  return (
    <>
      {/* ── Boost request dialog ── */}
      <AnimatePresence>
        {request && !boostActive && (
          <motion.div
            initial={{ opacity: 0, scale: 0.9, y: -20 }}
            animate={{ opacity: 1, scale: 1, y: 0 }}
            exit={{ opacity: 0, scale: 0.9, y: -20 }}
            transition={{ duration: 0.25 }}
            style={{
              position: 'absolute',
              top: '50%', left: '50%',
              transform: 'translate(-50%, -50%)',
              zIndex: 60,
              background: 'rgba(0, 5, 12, 0.98)',
              border: '1px solid var(--orange)',
              padding: '24px 28px',
              minWidth: 420,
              backdropFilter: 'blur(20px)',
              boxShadow: '0 0 40px rgba(255, 107, 0, 0.25)',
            }}
          >
            {/* Top accent */}
            <div style={{
              position: 'absolute', top: 0, left: 0, right: 0, height: 2,
              background: 'linear-gradient(90deg, transparent, var(--orange), transparent)',
            }} />

            <div style={{
              fontFamily: 'var(--font-title)',
              fontSize: 11, letterSpacing: '0.25em',
              color: 'var(--orange)', marginBottom: 14,
            }}>
              ⚡ CLOUD BOOST REQUESTED
            </div>

            <div style={{
              fontFamily: 'var(--font-hud)',
              fontSize: 15, color: 'var(--text)',
              lineHeight: 1.5, marginBottom: 6,
            }}>
              {request.reason}
            </div>

            <div style={{
              fontFamily: 'var(--font-mono)',
              fontSize: 10, color: 'var(--text-dim)',
              marginBottom: 20, lineHeight: 1.6,
            }}>
              This will activate cloud AI for 10 minutes, then auto-disable.
              {!navigator.onLine ? '' : ' Standard API costs apply during boost.'}
            </div>

            <div style={{ display: 'flex', gap: 10 }}>
              <button
                className="hud-btn"
                onClick={onApprove}
                style={{
                  flex: 1, padding: '10px',
                  borderColor: 'var(--orange)', color: 'var(--orange)',
                  background: 'rgba(255, 107, 0, 0.1)',
                  fontSize: 12, letterSpacing: '0.15em',
                }}
              >
                ⚡ APPROVE — 10 MIN
              </button>
              <button
                className="hud-btn danger"
                onClick={onDeny}
                style={{ padding: '10px 20px', fontSize: 12 }}
              >
                DENY
              </button>
            </div>

            <div style={{
              marginTop: 12, fontFamily: 'var(--font-mono)',
              fontSize: 9, color: 'var(--text-dim)', textAlign: 'center',
            }}>
              Say "yes" to approve · Say "no" to deny
            </div>
          </motion.div>
        )}
      </AnimatePresence>

      {/* ── Active boost HUD indicator (top bar) ── */}
      <AnimatePresence>
        {boostActive && (
          <motion.div
            initial={{ opacity: 0, y: -10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0, y: -10 }}
            style={{
              position: 'absolute',
              top: 14,
              left: '50%',
              transform: 'translateX(-50%)',
              zIndex: 25,
              display: 'flex',
              alignItems: 'center',
              gap: 10,
              background: isWarning
                ? 'rgba(255, 51, 85, 0.15)'
                : 'rgba(255, 107, 0, 0.12)',
              border: `1px solid ${isWarning ? 'var(--red)' : 'var(--orange)'}`,
              padding: '5px 14px',
              backdropFilter: 'blur(8px)',
            }}
          >
            <div style={{
              width: 6, height: 6, borderRadius: '50%',
              background: isWarning ? 'var(--red)' : 'var(--orange)',
              boxShadow: `0 0 8px ${isWarning ? 'var(--red)' : 'var(--orange)'}`,
              opacity: pulse ? 1 : 0.4,
              transition: 'opacity 0.5s',
            }} />
            <span style={{
              fontFamily: 'var(--font-title)',
              fontSize: 10, letterSpacing: '0.2em',
              color: isWarning ? 'var(--red)' : 'var(--orange)',
            }}>
              ⚡ CLOUD BOOST
            </span>
            <span style={{
              fontFamily: 'var(--font-mono)',
              fontSize: 12,
              color: isWarning ? 'var(--red)' : 'var(--orange)',
              minWidth: 38, textAlign: 'right',
            }}>
              {countdown}
            </span>
            <button
              onClick={onRevoke}
              style={{
                background: 'none', border: 'none',
                color: 'var(--text-dim)', cursor: 'pointer',
                fontSize: 12, padding: '0 2px',
              }}
              title="Revoke cloud boost"
            >
              ×
            </button>
          </motion.div>
        )}
      </AnimatePresence>
    </>
  )
}
