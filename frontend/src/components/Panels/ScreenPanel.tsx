import { ScreenContext } from '../../types/corvus'
import { format } from 'date-fns'

interface Props {
  context: ScreenContext | null
  onReadScreen: (monitor?: number) => void
  monitorCount?: number
}

export function ScreenPanel({ context, onReadScreen, monitorCount = 1 }: Props) {
  return (
    <div style={{ padding: '0 14px 10px' }}>
      <div style={{
        display: 'flex', alignItems: 'center', justifyContent: 'space-between',
        marginBottom: 8,
      }}>
        <div style={{ fontFamily: 'var(--font-mono)', fontSize: 9, color: 'var(--text-dim)', textTransform: 'uppercase', letterSpacing: '0.15em' }}>
          Screen Context
        </div>
        <div style={{ display: 'flex', gap: 4 }}>
          {Array.from({ length: monitorCount }, (_, i) => (
            <button
              key={i}
              className="hud-btn"
              style={{ padding: '3px 8px', fontSize: 9 }}
              onClick={() => onReadScreen(i)}
            >
              MON {i + 1}
            </button>
          ))}
        </div>
      </div>

      {!context ? (
        <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text-dim)' }}>
          No screen data — click MON or use pinch gesture
        </div>
      ) : (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 6 }}>
          <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
            <span style={{
              fontFamily: 'var(--font-title)', fontSize: 11, color: 'var(--cyan)',
              letterSpacing: '0.1em',
            }}>
              {context.active_app}
            </span>
            <span style={{ fontFamily: 'var(--font-mono)', fontSize: 9, color: 'var(--text-dim)' }}>
              {context.timestamp && format(new Date(context.timestamp), 'HH:mm:ss')}
            </span>
          </div>

          <div style={{ fontFamily: 'var(--font-hud)', fontSize: 12, color: 'var(--text)', lineHeight: 1.4 }}>
            {context.current_task}
          </div>

          {context.open_apps?.length > 0 && (
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: 3 }}>
              {context.open_apps.map((app, i) => (
                <span key={i} style={{
                  fontFamily: 'var(--font-mono)', fontSize: 9,
                  padding: '2px 6px',
                  border: '1px solid var(--border)',
                  color: app === context.active_app ? 'var(--cyan)' : 'var(--text-dim)',
                  borderColor: app === context.active_app ? 'var(--border-bright)' : 'var(--border)',
                }}>
                  {app}
                </span>
              ))}
            </div>
          )}

          {context.notable_text?.map((t, i) => (
            <div key={i} style={{
              fontFamily: 'var(--font-mono)', fontSize: 9,
              color: 'var(--orange)', paddingLeft: 8,
              borderLeft: '2px solid rgba(255, 107, 0, 0.4)',
            }}>
              {t}
            </div>
          ))}
        </div>
      )}
    </div>
  )
}
