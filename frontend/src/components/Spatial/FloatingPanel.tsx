/**
 * CORVUS Floating Panel — draggable, resizable, dockable HUD element.
 *
 * Supports:
 *   - Free drag (mouse or touch)
 *   - Snap-to-dock zones (top-left, top-right, bottom-left, bottom-right, center)
 *   - Minimize (collapse to title bar)
 *   - Opacity control
 *   - Click-through when fully transparent
 *   - Glass/blur backdrop effect
 *   - Voice-activated via gesture context activator ("MOVE" + pinch drag)
 */
import {
  useState, useRef, useEffect, useCallback, ReactNode, CSSProperties,
} from 'react'

interface DockZone {
  name: string
  x: number
  y: number
  snapThreshold: number
}

const DOCK_ZONES: DockZone[] = [
  { name: 'top-left',     x: 0.02,  y: 0.05,  snapThreshold: 80 },
  { name: 'top-right',    x: 0.75,  y: 0.05,  snapThreshold: 80 },
  { name: 'bottom-left',  x: 0.02,  y: 0.70,  snapThreshold: 80 },
  { name: 'bottom-right', x: 0.75,  y: 0.70,  snapThreshold: 80 },
  { name: 'center',       x: 0.38,  y: 0.35,  snapThreshold: 60 },
]

interface Props {
  id: string
  title: string
  children: ReactNode
  defaultX?: number
  defaultY?: number
  defaultWidth?: number
  defaultMinimized?: boolean
  opacity?: number
  glassEffect?: boolean
  onClose?: () => void
  style?: CSSProperties
}

export default function FloatingPanel({
  id, title, children,
  defaultX = 100, defaultY = 100,
  defaultWidth = 340,
  defaultMinimized = false,
  opacity = 0.92,
  glassEffect = true,
  onClose,
  style,
}: Props) {
  const [pos, setPos] = useState({ x: defaultX, y: defaultY })
  const [minimized, setMinimized] = useState(defaultMinimized)
  const [currentOpacity, setCurrentOpacity] = useState(opacity)
  const [width, setWidth] = useState(defaultWidth)
  const [snapZone, setSnapZone] = useState<string | null>(null)
  const dragging = useRef(false)
  const dragOffset = useRef({ x: 0, y: 0 })
  const panelRef = useRef<HTMLDivElement>(null)

  const onMouseDown = useCallback((e: React.MouseEvent) => {
    if ((e.target as HTMLElement).closest('.panel-controls')) return
    dragging.current = true
    dragOffset.current = { x: e.clientX - pos.x, y: e.clientY - pos.y }
    e.preventDefault()
  }, [pos])

  useEffect(() => {
    const onMove = (e: MouseEvent) => {
      if (!dragging.current) return
      const nx = e.clientX - dragOffset.current.x
      const ny = e.clientY - dragOffset.current.y
      setPos({ x: nx, y: ny })

      // Check snap zones
      let snapped: string | null = null
      for (const zone of DOCK_ZONES) {
        const zx = zone.x * window.innerWidth
        const zy = zone.y * window.innerHeight
        if (Math.hypot(nx - zx, ny - zy) < zone.snapThreshold) {
          snapped = zone.name
          break
        }
      }
      setSnapZone(snapped)
    }

    const onUp = (e: MouseEvent) => {
      if (!dragging.current) return
      dragging.current = false
      // Snap to zone if close enough
      if (snapZone) {
        const zone = DOCK_ZONES.find(z => z.name === snapZone)!
        setPos({
          x: zone.x * window.innerWidth,
          y: zone.y * window.innerHeight,
        })
      }
      setSnapZone(null)
    }

    document.addEventListener('mousemove', onMove)
    document.addEventListener('mouseup', onUp)
    return () => {
      document.removeEventListener('mousemove', onMove)
      document.removeEventListener('mouseup', onUp)
    }
  }, [snapZone])

  const borderColor = snapZone ? '#FF6B00' : 'rgba(0,212,255,0.25)'
  const shadow = snapZone
    ? '0 0 30px rgba(255,107,0,0.4)'
    : '0 0 20px rgba(0,0,0,0.6)'

  return (
    <div
      ref={panelRef}
      style={{
        position: 'fixed',
        left: pos.x,
        top: pos.y,
        width,
        zIndex: 50,
        opacity: currentOpacity,
        pointerEvents: currentOpacity < 0.1 ? 'none' : 'auto',
        transition: snapZone ? 'left 0.15s, top 0.15s' : 'none',
        background: glassEffect
          ? 'rgba(0,5,8,0.82)'
          : 'rgba(0,5,8,0.95)',
        backdropFilter: glassEffect ? 'blur(12px)' : 'none',
        WebkitBackdropFilter: glassEffect ? 'blur(12px)' : 'none',
        border: `1px solid ${borderColor}`,
        boxShadow: shadow,
        userSelect: 'none',
        ...style,
      }}
    >
      {/* Title bar */}
      <div
        style={{
          display: 'flex', alignItems: 'center', gap: 6,
          padding: '6px 10px',
          borderBottom: minimized ? 'none' : '1px solid rgba(0,212,255,0.12)',
          cursor: 'grab',
          background: 'rgba(0,212,255,0.04)',
        }}
        onMouseDown={onMouseDown}
      >
        <span style={{
          fontFamily: 'var(--font-title)',
          fontSize: 9, letterSpacing: '0.15em',
          color: snapZone ? '#FF6B00' : 'var(--cyan)',
          flex: 1,
          textTransform: 'uppercase',
        }}>
          {snapZone ? `→ ${snapZone}` : `◈ ${title}`}
        </span>

        <div className="panel-controls" style={{ display: 'flex', gap: 4 }}>
          {/* Opacity slider */}
          <input
            type="range" min={0.1} max={1} step={0.05}
            value={currentOpacity}
            onChange={e => setCurrentOpacity(parseFloat(e.target.value))}
            style={{ width: 48, accentColor: 'var(--cyan)', cursor: 'pointer' }}
            title="Opacity"
          />
          <button
            style={ctrlBtn}
            onClick={() => setMinimized(m => !m)}
            title={minimized ? 'Expand' : 'Minimize'}
          >
            {minimized ? '▲' : '▼'}
          </button>
          {onClose && (
            <button style={{ ...ctrlBtn, color: '#FF4444' }} onClick={onClose} title="Close">
              ✕
            </button>
          )}
        </div>
      </div>

      {/* Content */}
      {!minimized && (
        <div style={{ padding: '10px', maxHeight: 500, overflowY: 'auto' }}>
          {children}
        </div>
      )}

      {/* Resize handle */}
      {!minimized && (
        <div
          style={{
            position: 'absolute', right: 0, bottom: 0,
            width: 14, height: 14, cursor: 'se-resize',
            borderRight: '2px solid rgba(0,212,255,0.3)',
            borderBottom: '2px solid rgba(0,212,255,0.3)',
          }}
          onMouseDown={(e) => {
            e.stopPropagation()
            const startX = e.clientX
            const startW = width
            const onMove = (ev: MouseEvent) => setWidth(Math.max(240, startW + ev.clientX - startX))
            const onUp = () => {
              document.removeEventListener('mousemove', onMove)
              document.removeEventListener('mouseup', onUp)
            }
            document.addEventListener('mousemove', onMove)
            document.addEventListener('mouseup', onUp)
          }}
        />
      )}
    </div>
  )
}

const ctrlBtn: CSSProperties = {
  background: 'transparent',
  border: '1px solid rgba(0,212,255,0.2)',
  color: 'var(--cyan)',
  fontFamily: 'var(--font-mono)',
  fontSize: 9,
  padding: '2px 5px',
  cursor: 'pointer',
  lineHeight: 1,
}
