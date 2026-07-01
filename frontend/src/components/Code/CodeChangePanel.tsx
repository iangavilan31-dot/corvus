import { motion, AnimatePresence } from 'framer-motion'
import { CodeChangeResult, PointerElement } from '../../types/corvus'
import { format } from 'date-fns'

interface Props {
  change: CodeChangeResult | null
  pointedElement: PointerElement | null
  workspace: string | null
  onSetWorkspace: (path: string) => void
  onDismiss: () => void
}

export function CodeChangePanel({ change, pointedElement, workspace, onSetWorkspace, onDismiss }: Props) {
  return (
    <AnimatePresence>
      {(change || pointedElement) && (
        <motion.div
          initial={{ opacity: 0, x: 40 }}
          animate={{ opacity: 1, x: 0 }}
          exit={{ opacity: 0, x: 40 }}
          transition={{ duration: 0.3 }}
          style={{
            position: 'absolute',
            right: 320,
            top: 90,
            width: 380,
            maxHeight: '60vh',
            background: 'rgba(0, 8, 16, 0.97)',
            border: '1px solid var(--border)',
            backdropFilter: 'blur(16px)',
            zIndex: 40,
            overflow: 'hidden',
            display: 'flex',
            flexDirection: 'column',
          }}
        >
          {/* Header */}
          <div style={{
            padding: '10px 14px',
            borderBottom: '1px solid var(--border)',
            display: 'flex',
            alignItems: 'center',
            justifyContent: 'space-between',
            background: 'rgba(0, 212, 255, 0.05)',
          }}>
            <span style={{
              fontFamily: 'var(--font-title)',
              fontSize: 10,
              letterSpacing: '0.2em',
              color: 'var(--cyan)',
            }}>
              ⌥ CORVUS CODER
            </span>
            <button
              onClick={onDismiss}
              style={{ background: 'none', border: 'none', color: 'var(--text-dim)', cursor: 'pointer', fontSize: 14 }}
            >×</button>
          </div>

          <div style={{ overflow: 'auto', flex: 1, padding: '12px 14px' }}>
            {/* Pointed element */}
            {pointedElement && (
              <div style={{ marginBottom: 12 }}>
                <div style={{
                  fontFamily: 'var(--font-mono)', fontSize: 9,
                  color: 'var(--text-dim)', letterSpacing: '0.15em',
                  textTransform: 'uppercase', marginBottom: 6,
                }}>
                  Pointing at
                </div>
                <div style={{
                  padding: '8px 12px',
                  border: '1px solid var(--green)',
                  background: 'var(--green-dim)',
                  display: 'flex', flexDirection: 'column', gap: 4,
                }}>
                  <div style={{ fontFamily: 'var(--font-hud)', fontSize: 14, color: 'var(--green)', fontWeight: 600 }}>
                    {pointedElement.element}
                  </div>
                  <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text-dim)' }}>
                    {pointedElement.description}
                  </div>
                  {pointedElement.css_hints?.length > 0 && (
                    <div style={{ display: 'flex', gap: 4, flexWrap: 'wrap', marginTop: 2 }}>
                      {pointedElement.css_hints.slice(0, 4).map((h, i) => (
                        <code key={i} style={{
                          fontFamily: 'var(--font-mono)', fontSize: 9,
                          padding: '2px 6px',
                          background: 'rgba(0, 212, 255, 0.1)',
                          border: '1px solid var(--border)',
                          color: 'var(--cyan)',
                        }}>{h}</code>
                      ))}
                    </div>
                  )}
                  <div style={{ fontFamily: 'var(--font-mono)', fontSize: 9, color: 'var(--text-dim)', marginTop: 2 }}>
                    Confidence: {Math.round(pointedElement.confidence * 100)}% · {pointedElement.location}
                  </div>
                </div>
              </div>
            )}

            {/* Code changes */}
            {change && (
              <>
                <div style={{
                  fontFamily: 'var(--font-mono)', fontSize: 9,
                  color: 'var(--text-dim)', letterSpacing: '0.15em',
                  textTransform: 'uppercase', marginBottom: 6,
                }}>
                  Changes Applied
                </div>

                <div style={{
                  fontFamily: 'var(--font-hud)', fontSize: 13,
                  color: 'var(--text)', marginBottom: 10, lineHeight: 1.5,
                }}>
                  {change.summary}
                </div>

                {change.applied?.map((c, i) => (
                  <FileDiff key={i} change={c} />
                ))}

                {change.errors?.length > 0 && (
                  <div style={{ marginTop: 8 }}>
                    {change.errors.map((e, i) => (
                      <div key={i} style={{
                        fontFamily: 'var(--font-mono)', fontSize: 9,
                        color: 'var(--red)', padding: '4px 8px',
                        borderLeft: '2px solid var(--red)',
                        marginBottom: 4,
                      }}>
                        ✗ {e}
                      </div>
                    ))}
                  </div>
                )}

                {change.commands?.length > 0 && (
                  <div style={{ marginTop: 10 }}>
                    <div style={{ fontFamily: 'var(--font-mono)', fontSize: 9, color: 'var(--text-dim)', marginBottom: 4 }}>
                      SUGGESTED COMMANDS
                    </div>
                    {change.commands.map((cmd, i) => (
                      <code key={i} style={{
                        display: 'block',
                        fontFamily: 'var(--font-mono)', fontSize: 10,
                        color: 'var(--green)',
                        padding: '3px 8px',
                        background: 'rgba(0, 255, 136, 0.05)',
                        border: '1px solid rgba(0, 255, 136, 0.2)',
                        marginBottom: 3,
                      }}>{cmd}</code>
                    ))}
                  </div>
                )}
              </>
            )}
          </div>
        </motion.div>
      )}
    </AnimatePresence>
  )
}

function FileDiff({ change }: { change: { file: string; description: string; find: string; replace: string } }) {
  return (
    <div style={{
      marginBottom: 10,
      border: '1px solid var(--border)',
      overflow: 'hidden',
    }}>
      <div style={{
        padding: '5px 10px',
        background: 'rgba(0, 212, 255, 0.08)',
        borderBottom: '1px solid var(--border)',
        fontFamily: 'var(--font-mono)', fontSize: 9,
        color: 'var(--cyan)',
        display: 'flex', justifyContent: 'space-between',
      }}>
        <span>{change.file}</span>
        <span style={{ color: 'var(--green)' }}>✓ applied</span>
      </div>
      {change.description && (
        <div style={{ padding: '4px 10px', fontFamily: 'var(--font-hud)', fontSize: 11, color: 'var(--text-dim)' }}>
          {change.description}
        </div>
      )}
      {change.find && (
        <div style={{
          padding: '4px 10px',
          background: 'rgba(255, 51, 85, 0.08)',
          borderTop: '1px solid rgba(255, 51, 85, 0.2)',
          fontFamily: 'var(--font-mono)', fontSize: 9,
          color: 'var(--red)',
          whiteSpace: 'pre-wrap', wordBreak: 'break-all',
        }}>
          - {change.find.slice(0, 120)}{change.find.length > 120 ? '...' : ''}
        </div>
      )}
      {change.replace && (
        <div style={{
          padding: '4px 10px',
          background: 'rgba(0, 255, 136, 0.06)',
          fontFamily: 'var(--font-mono)', fontSize: 9,
          color: 'var(--green)',
          whiteSpace: 'pre-wrap', wordBreak: 'break-all',
        }}>
          + {change.replace.slice(0, 120)}{change.replace.length > 120 ? '...' : ''}
        </div>
      )}
    </div>
  )
}
