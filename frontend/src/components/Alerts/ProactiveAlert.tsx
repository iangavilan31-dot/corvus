import { useEffect, useState } from 'react'
import { motion, AnimatePresence } from 'framer-motion'
import { AlertEvent } from '../../types/corvus'
import { format } from 'date-fns'

interface Props {
  alerts: AlertEvent[]
  onDismiss: (id: string) => void
}

const PRIORITY_COLOR = {
  low: 'var(--cyan)',
  medium: 'var(--orange)',
  high: 'var(--red)',
}

const PRIORITY_ICON = {
  low: '◈',
  medium: '⚠',
  high: '⊗',
}

export function ProactiveAlert({ alerts, onDismiss }: Props) {
  return (
    <div style={{
      position: 'absolute',
      top: 90,
      left: '50%',
      transform: 'translateX(-50%)',
      zIndex: 50,
      display: 'flex',
      flexDirection: 'column',
      gap: 8,
      pointerEvents: 'all',
      minWidth: 400,
      maxWidth: 600,
    }}>
      <AnimatePresence>
        {alerts.slice(0, 3).map(alert => (
          <AlertCard key={alert.id} alert={alert} onDismiss={onDismiss} />
        ))}
      </AnimatePresence>
    </div>
  )
}

function AlertCard({ alert, onDismiss }: { alert: AlertEvent; onDismiss: (id: string) => void }) {
  const [visible, setVisible] = useState(true)
  const color = PRIORITY_COLOR[alert.priority]
  const icon = PRIORITY_ICON[alert.priority]

  useEffect(() => {
    const t = setTimeout(() => {
      setVisible(false)
      setTimeout(() => onDismiss(alert.id), 400)
    }, alert.priority === 'high' ? 12000 : 8000)
    return () => clearTimeout(t)
  }, [alert.id, alert.priority, onDismiss])

  return (
    <motion.div
      initial={{ opacity: 0, y: -20, scaleX: 0.8 }}
      animate={{ opacity: 1, y: 0, scaleX: 1 }}
      exit={{ opacity: 0, y: -12, scaleX: 0.9 }}
      transition={{ duration: 0.3, ease: 'easeOut' }}
      style={{
        background: 'rgba(0, 8, 16, 0.95)',
        border: `1px solid ${color}`,
        padding: '10px 16px',
        display: 'flex',
        alignItems: 'flex-start',
        gap: 12,
        backdropFilter: 'blur(12px)',
        boxShadow: `0 0 20px ${color}33`,
      }}
    >
      <span style={{ color, fontSize: 16, flexShrink: 0, marginTop: 1 }}>{icon}</span>
      <div style={{ flex: 1 }}>
        <div style={{
          fontFamily: 'var(--font-hud)',
          fontSize: 13,
          color: 'var(--text)',
          lineHeight: 1.4,
        }}>
          {alert.message}
        </div>
        <div style={{
          fontFamily: 'var(--font-mono)',
          fontSize: 9,
          color: 'var(--text-dim)',
          marginTop: 4,
        }}>
          CORVUS · {format(new Date(alert.timestamp), 'HH:mm:ss')}
        </div>
      </div>
      <button
        onClick={() => { setVisible(false); setTimeout(() => onDismiss(alert.id), 400) }}
        style={{
          background: 'none',
          border: 'none',
          color: 'var(--text-dim)',
          cursor: 'pointer',
          fontSize: 14,
          flexShrink: 0,
          padding: '0 2px',
        }}
      >
        ×
      </button>
    </motion.div>
  )
}
