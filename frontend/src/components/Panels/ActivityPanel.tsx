import { useEffect, useRef } from 'react'
import { ActivityEntry } from '../../types/corvus'
import { format } from 'date-fns'

interface Props {
  activities: ActivityEntry[]
}

export function ActivityPanel({ activities }: Props) {
  const bodyRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    if (bodyRef.current) bodyRef.current.scrollTop = 0
  }, [activities.length])

  return (
    <div className="panel panel-activity">
      <div className="panel-header">
        <span className="panel-icon">◈</span>
        <span className="panel-title">Activity Stream</span>
      </div>
      <div className="panel-body" ref={bodyRef}>
        {activities.length === 0 && (
          <div style={{ color: 'var(--text-dim)', fontFamily: 'var(--font-mono)', fontSize: 10, padding: '8px 0' }}>
            Awaiting activity...
          </div>
        )}
        {activities.map(entry => (
          <div key={entry.id} className={`activity-entry type-${entry.type}`}>
            <span className="activity-time">
              {format(new Date(entry.timestamp), 'HH:mm:ss')}
            </span>
            <span className="activity-content">{entry.content}</span>
          </div>
        ))}
      </div>
    </div>
  )
}
