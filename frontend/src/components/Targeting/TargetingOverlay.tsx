import { useState, useRef, useCallback, useEffect, MouseEvent } from 'react'
import type { RegionCapture } from '../../types/corvus'

interface SelectionBox {
  x1: number; y1: number; x2: number; y2: number
}

interface Props {
  visible: boolean
  onClose: () => void
  onCaptureRegion: (xPct: number, yPct: number, wPct: number, hPct: number) => void
  onCodeRequest: (intent: string, elementContext: string) => void
  regionCapture: RegionCapture | null
  onClear: () => void
}

const PANEL_W = 420
const PANEL_H = 480
const IMG_H = 220

export function TargetingOverlay({ visible, onClose, onCaptureRegion, onCodeRequest, regionCapture, onClear }: Props) {
  const [pos, setPos] = useState({ x: 60, y: 80 })
  const [intent, setIntent] = useState('')
  const [selection, setSelection] = useState<SelectionBox | null>(null)
  const [isSelecting, setIsSelecting] = useState(false)
  const [selStart, setSelStart] = useState({ x: 0, y: 0 })
  const [listening, setListening] = useState(false)
  const [monitor, setMonitor] = useState(0)

  const panelRef = useRef<HTMLDivElement>(null)
  const imgRef = useRef<HTMLImageElement>(null)
  const dragging = useRef(false)
  const dragOffset = useRef({ x: 0, y: 0 })
  const recognitionRef = useRef<any>(null)

  // ── Drag panel ─────────────────────────────────────────────────────────────
  const onDragStart = useCallback((e: MouseEvent) => {
    dragging.current = true
    dragOffset.current = { x: e.clientX - pos.x, y: e.clientY - pos.y }
    e.preventDefault()
  }, [pos])

  useEffect(() => {
    const onMove = (e: globalThis.MouseEvent) => {
      if (!dragging.current) return
      setPos({
        x: Math.max(0, Math.min(window.innerWidth - PANEL_W, e.clientX - dragOffset.current.x)),
        y: Math.max(0, Math.min(window.innerHeight - PANEL_H, e.clientY - dragOffset.current.y)),
      })
    }
    const onUp = () => { dragging.current = false }
    window.addEventListener('mousemove', onMove)
    window.addEventListener('mouseup', onUp)
    return () => { window.removeEventListener('mousemove', onMove); window.removeEventListener('mouseup', onUp) }
  }, [])

  // ── Voice input ────────────────────────────────────────────────────────────
  const startVoice = useCallback(() => {
    const w = window as any
    const SR = w.SpeechRecognition ?? w.webkitSpeechRecognition
    if (!SR) return
    const rec = new SR()
    rec.lang = 'en-US'
    rec.interimResults = false
    rec.onresult = (e: any) => setIntent(e.results[0][0].transcript)
    rec.onend = () => setListening(false)
    rec.start()
    recognitionRef.current = rec
    setListening(true)
  }, [])

  // ── Capture region from overlay position ───────────────────────────────────
  const captureFromPosition = useCallback(() => {
    // Use the panel's screen position as a percentage of the active monitor
    const x = pos.x / window.innerWidth
    const y = pos.y / window.innerHeight
    const w = PANEL_W / window.innerWidth
    const h = IMG_H / window.innerHeight
    onCaptureRegion(x, y, w, h)
  }, [pos, onCaptureRegion])

  // ── Capture selection within the screenshot preview ────────────────────────
  const getImgDims = () => {
    const el = imgRef.current
    if (!el) return null
    return el.getBoundingClientRect()
  }

  const onImgMouseDown = useCallback((e: MouseEvent) => {
    const rect = getImgDims()
    if (!rect) return
    const x = e.clientX - rect.left
    const y = e.clientY - rect.top
    setSelStart({ x, y })
    setSelection({ x1: x, y1: y, x2: x, y2: y })
    setIsSelecting(true)
    e.preventDefault()
  }, [])

  const onImgMouseMove = useCallback((e: MouseEvent) => {
    if (!isSelecting) return
    const rect = getImgDims()
    if (!rect) return
    setSelection(prev => prev ? ({
      ...prev,
      x2: e.clientX - rect.left,
      y2: e.clientY - rect.top,
    }) : null)
  }, [isSelecting])

  const onImgMouseUp = useCallback((e: MouseEvent) => {
    if (!isSelecting || !regionCapture?.image) return
    setIsSelecting(false)
    const rect = getImgDims()
    if (!rect) return
    const x2 = e.clientX - rect.left
    const y2 = e.clientY - rect.top
    const x1 = selStart.x
    const y1 = selStart.y
    if (Math.abs(x2 - x1) < 5 && Math.abs(y2 - y1) < 5) {
      setSelection(null)
      return
    }
    // Convert selection to % of original screenshot and re-capture that sub-region
    const iW = rect.width
    const iH = rect.height
    const base = regionCapture.coords ?? { x_pct: 0, y_pct: 0, w_pct: 1, h_pct: 1 }
    const sx = Math.min(x1, x2) / iW
    const sy = Math.min(y1, y2) / iH
    const sw = Math.abs(x2 - x1) / iW
    const sh = Math.abs(y2 - y1) / iH
    onCaptureRegion(
      base.x_pct + sx * base.w_pct,
      base.y_pct + sy * base.h_pct,
      sw * base.w_pct,
      sh * base.h_pct,
    )
  }, [isSelecting, selStart, regionCapture, onCaptureRegion])

  const handleApply = useCallback(() => {
    if (!intent.trim()) return
    onCodeRequest(intent.trim(), regionCapture?.analysis ?? '')
    setIntent('')
    onClear()
    setSelection(null)
  }, [intent, regionCapture, onCodeRequest, onClear])

  if (!visible) return null

  const selBox = selection ? {
    left: Math.min(selection.x1, selection.x2),
    top: Math.min(selection.y1, selection.y2),
    width: Math.abs(selection.x2 - selection.x1),
    height: Math.abs(selection.y2 - selection.y1),
  } : null

  return (
    <div
      ref={panelRef}
      style={{
        position: 'fixed',
        left: pos.x,
        top: pos.y,
        width: PANEL_W,
        zIndex: 9000,
        background: 'rgba(0, 5, 10, 0.94)',
        border: '1px solid var(--orange)',
        backdropFilter: 'blur(12px)',
        boxShadow: '0 0 40px rgba(255,107,0,0.25), inset 0 0 60px rgba(255,107,0,0.03)',
        userSelect: 'none',
      }}
    >
      {/* Corner decorations */}
      {(['tl','tr','bl','br'] as const).map(c => (
        <div key={c} style={{
          position: 'absolute',
          width: 10, height: 10,
          ...(c.includes('t') ? { top: -1 } : { bottom: -1 }),
          ...(c.includes('l') ? { left: -1 } : { right: -1 }),
          borderTop: c.includes('t') ? '2px solid var(--orange)' : 'none',
          borderBottom: c.includes('b') ? '2px solid var(--orange)' : 'none',
          borderLeft: c.includes('l') ? '2px solid var(--orange)' : 'none',
          borderRight: c.includes('r') ? '2px solid var(--orange)' : 'none',
        }} />
      ))}

      {/* Header / drag handle */}
      <div
        onMouseDown={onDragStart}
        style={{
          padding: '8px 12px',
          borderBottom: '1px solid rgba(255,107,0,0.3)',
          display: 'flex',
          alignItems: 'center',
          justifyContent: 'space-between',
          cursor: 'grab',
          background: 'rgba(255,107,0,0.06)',
        }}
      >
        <div style={{ display: 'flex', alignItems: 'center', gap: 10 }}>
          <div style={{
            width: 8, height: 8, borderRadius: '50%',
            background: 'var(--orange)',
            boxShadow: '0 0 8px var(--orange)',
            animation: 'pulse 1.5s infinite',
          }} />
          <span style={{
            fontFamily: 'var(--font-title)',
            fontSize: 9,
            letterSpacing: '0.25em',
            color: 'var(--orange)',
          }}>
            ⊕ TARGETING SYSTEM
          </span>
          <span style={{
            fontFamily: 'var(--font-mono)',
            fontSize: 8,
            color: 'var(--text-dim)',
          }}>
            DRAG · POINT · SPEAK
          </span>
        </div>
        <div style={{ display: 'flex', gap: 6, alignItems: 'center' }}>
          <select
            value={monitor}
            onChange={e => setMonitor(Number(e.target.value))}
            onMouseDown={e => e.stopPropagation()}
            style={{
              background: 'transparent',
              border: '1px solid rgba(255,107,0,0.3)',
              color: 'var(--text-dim)',
              fontFamily: 'var(--font-mono)',
              fontSize: 8,
              padding: '2px 4px',
              cursor: 'pointer',
            }}
          >
            <option value={0}>MON 1</option>
            <option value={1}>MON 2</option>
            <option value={2}>MON 3</option>
          </select>
          <button
            onMouseDown={e => e.stopPropagation()}
            onClick={onClose}
            className="hud-btn danger"
            style={{ padding: '2px 8px', fontSize: 8 }}
          >
            ✗
          </button>
        </div>
      </div>

      {/* Screenshot preview / targeting zone */}
      <div style={{ position: 'relative', height: IMG_H, background: '#000', overflow: 'hidden' }}>
        {regionCapture?.image ? (
          <>
            <img
              ref={imgRef}
              src={`data:image/jpeg;base64,${regionCapture.image}`}
              alt="captured region"
              draggable={false}
              onMouseDown={onImgMouseDown}
              onMouseMove={onImgMouseMove}
              onMouseUp={onImgMouseUp}
              style={{
                width: '100%',
                height: IMG_H,
                objectFit: 'contain',
                cursor: 'crosshair',
                display: 'block',
              }}
            />
            {/* Selection rectangle */}
            {selBox && (
              <div style={{
                position: 'absolute',
                left: selBox.left,
                top: selBox.top,
                width: selBox.width,
                height: selBox.height,
                border: '1px solid var(--cyan)',
                background: 'rgba(0,212,255,0.1)',
                boxShadow: '0 0 10px rgba(0,212,255,0.4)',
                pointerEvents: 'none',
              }}>
                <div style={{
                  position: 'absolute',
                  top: -1, left: -1,
                  width: 6, height: 6,
                  border: '1px solid var(--cyan)',
                  background: 'var(--cyan)',
                }} />
                <div style={{
                  position: 'absolute',
                  bottom: -1, right: -1,
                  width: 6, height: 6,
                  border: '1px solid var(--cyan)',
                  background: 'var(--cyan)',
                }} />
              </div>
            )}
            {/* Crosshair overlay */}
            <div style={{
              position: 'absolute',
              inset: 0,
              pointerEvents: 'none',
              backgroundImage: 'linear-gradient(rgba(255,107,0,0.04) 1px, transparent 1px), linear-gradient(90deg, rgba(255,107,0,0.04) 1px, transparent 1px)',
              backgroundSize: '20px 20px',
            }} />
          </>
        ) : (
          /* Empty targeting reticle */
          <div style={{
            width: '100%',
            height: '100%',
            display: 'flex',
            flexDirection: 'column',
            alignItems: 'center',
            justifyContent: 'center',
            gap: 12,
          }}>
            {/* Animated crosshair */}
            <div style={{ position: 'relative', width: 80, height: 80 }}>
              <div style={{
                position: 'absolute',
                inset: 0,
                border: '1px solid rgba(255,107,0,0.3)',
                borderRadius: '50%',
                animation: 'pulse 2s infinite',
              }} />
              <div style={{
                position: 'absolute',
                inset: 10,
                border: '1px solid rgba(255,107,0,0.5)',
              }} />
              <div style={{
                position: 'absolute',
                left: '50%', top: 0, bottom: 0,
                width: 1, background: 'rgba(255,107,0,0.4)',
              }} />
              <div style={{
                position: 'absolute',
                top: '50%', left: 0, right: 0,
                height: 1, background: 'rgba(255,107,0,0.4)',
              }} />
              <div style={{
                position: 'absolute',
                inset: '40%',
                background: 'var(--orange)',
                borderRadius: '50%',
                boxShadow: '0 0 8px var(--orange)',
              }} />
            </div>
            <span style={{
              fontFamily: 'var(--font-mono)',
              fontSize: 9,
              color: 'var(--text-dim)',
              letterSpacing: '0.15em',
              textAlign: 'center',
              lineHeight: 1.8,
            }}>
              DRAG PANEL OVER TARGET<br />
              THEN PRESS CAPTURE
            </span>
          </div>
        )}
      </div>

      {/* Element analysis */}
      <div style={{
        padding: '6px 12px',
        minHeight: 32,
        borderTop: '1px solid rgba(255,107,0,0.15)',
        borderBottom: '1px solid rgba(255,107,0,0.15)',
        background: regionCapture?.error ? 'rgba(255,51,85,0.05)' : 'rgba(255,107,0,0.03)',
      }}>
        {regionCapture?.analysis ? (
          <>
            <span style={{
              fontFamily: 'var(--font-mono)',
              fontSize: 8,
              color: 'var(--orange)',
              letterSpacing: '0.15em',
              display: 'block',
              marginBottom: 3,
            }}>
              IDENTIFIED ELEMENT
            </span>
            <span style={{
              fontFamily: 'var(--font-hud)',
              fontSize: 10,
              color: 'var(--text)',
              lineHeight: 1.5,
            }}>
              {regionCapture.analysis}
            </span>
          </>
        ) : (
          <span style={{
            fontFamily: 'var(--font-mono)',
            fontSize: 9,
            color: 'var(--text-dim)',
          }}>
            {regionCapture?.error ? '⚠ Capture failed' : 'No element identified yet'}
          </span>
        )}
      </div>

      {/* Controls */}
      <div style={{ padding: '10px 12px', display: 'flex', flexDirection: 'column', gap: 8 }}>
        {/* Capture button row */}
        <div style={{ display: 'flex', gap: 6 }}>
          <button
            className="hud-btn"
            onClick={captureFromPosition}
            style={{
              flex: 1, padding: '7px', fontSize: 9,
              borderColor: 'var(--orange)', color: 'var(--orange)',
              letterSpacing: '0.12em',
            }}
          >
            ⊕ CAPTURE REGION
          </button>
          {regionCapture?.image && (
            <button
              className="hud-btn"
              onClick={() => { onClear(); setSelection(null) }}
              style={{ padding: '7px 10px', fontSize: 9 }}
            >
              ↺
            </button>
          )}
        </div>

        {regionCapture?.image && (
          <div style={{
            fontFamily: 'var(--font-mono)',
            fontSize: 8,
            color: 'var(--text-dim)',
            textAlign: 'center',
            letterSpacing: '0.1em',
          }}>
            DRAG TO SELECT SUB-REGION · RECAPTURES ZOOMED VIEW
          </div>
        )}

        {/* Intent input */}
        <div style={{ display: 'flex', gap: 6 }}>
          <input
            value={intent}
            onChange={e => setIntent(e.target.value)}
            onKeyDown={e => e.key === 'Enter' && handleApply()}
            placeholder="Describe what to fix..."
            style={{
              flex: 1,
              background: 'rgba(255,255,255,0.04)',
              border: '1px solid rgba(255,107,0,0.25)',
              color: 'var(--text)',
              padding: '7px 10px',
              fontFamily: 'var(--font-hud)',
              fontSize: 11,
              outline: 'none',
            }}
          />
          <button
            className="hud-btn"
            onClick={startVoice}
            style={{
              padding: '7px 10px', fontSize: 10,
              borderColor: listening ? 'var(--green)' : 'rgba(255,255,255,0.15)',
              color: listening ? 'var(--green)' : 'var(--text-dim)',
              background: listening ? 'rgba(0,255,136,0.08)' : 'transparent',
            }}
          >
            {listening ? '◉' : '🎤'}
          </button>
        </div>

        {/* Quick intents */}
        <div style={{ display: 'flex', flexWrap: 'wrap', gap: 4 }}>
          {[
            'fix this bug', 'make it look better', 'change the color',
            'resize this', 'make it responsive', 'add hover effect',
          ].map(q => (
            <button
              key={q}
              className="hud-btn"
              onClick={() => setIntent(q)}
              style={{ padding: '2px 7px', fontSize: 8, letterSpacing: '0.04em' }}
            >
              {q}
            </button>
          ))}
        </div>

        {/* Apply */}
        <button
          className="hud-btn"
          onClick={handleApply}
          disabled={!intent.trim()}
          style={{
            width: '100%', padding: '9px', fontSize: 10,
            borderColor: intent.trim() ? 'var(--green)' : 'rgba(255,255,255,0.1)',
            color: intent.trim() ? 'var(--green)' : 'var(--text-dim)',
            letterSpacing: '0.15em',
            opacity: intent.trim() ? 1 : 0.4,
          }}
        >
          ▶ APPLY TO CODE
        </button>
      </div>
    </div>
  )
}
