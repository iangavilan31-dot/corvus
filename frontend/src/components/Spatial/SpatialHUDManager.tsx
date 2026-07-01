/**
 * CORVUS Spatial HUD Manager
 *
 * Controls which floating panels are active and their initial positions.
 * Also renders the floating 3D neural graph overlay.
 *
 * Voice activator:
 *   "CORVUS, float neural graph" → opens 3D graph as floating overlay
 *   "CORVUS, float ambient" → shows ambient genius status
 *   "CORVUS, close floats" → closes all floating panels
 */
import { useState, useEffect } from 'react'
import FloatingPanel from './FloatingPanel'
import NeuralGraph3D from '../Neural/NeuralGraph3D'

interface GraphNode {
  id: string
  label: string
  type: string
  weight: number
  connections: string[]
  timestamp?: string
}

interface AmbientResult {
  task: string
  result: string
  timestamp: string
  tasks_done: number
}

interface Props {
  neuralNodes: GraphNode[]
  send: (msg: object) => void
}

type PanelId = 'neural3d' | 'ambient' | 'intent'

export default function SpatialHUDManager({ neuralNodes, send }: Props) {
  const [openPanels, setOpenPanels] = useState<Set<PanelId>>(new Set())
  const [ambientState, setAmbientState] = useState<{ active: boolean; tasks_done: number; idle_sec?: number } | null>(null)
  const [ambientResults, setAmbientResults] = useState<AmbientResult[]>([])
  const [selectedNode, setSelectedNode] = useState<GraphNode | null>(null)
  const [isolatedNode, setIsolatedNode] = useState<string | null>(null)
  const [voiceMode, setVoiceMode] = useState<'normal' | 'silenced'>('normal')

  useEffect(() => {
    const handler = (e: Event) => {
      const msg = (e as CustomEvent).detail
      if (msg.type === 'ambient_genius_state') {
        setAmbientState(msg.data)
      }
      if (msg.type === 'ambient_genius_result') {
        setAmbientResults(prev => [msg.data, ...prev].slice(0, 20))
      }
      if (msg.type === 'voice_mode') {
        setVoiceMode(msg.data.silenced ? 'silenced' : 'normal')
      }
      // Voice commands for spatial panels
      if (msg.type === 'transcript') {
        const text: string = msg.data?.text ?? ''
        const tl = text.toLowerCase()
        if (tl.includes('float neural') || tl.includes('open graph') || tl.includes('show graph')) {
          setOpenPanels(p => new Set([...p, 'neural3d']))
        }
        if (tl.includes('float ambient') || tl.includes('ambient status')) {
          setOpenPanels(p => new Set([...p, 'ambient']))
        }
        if (tl.includes('float intent') || tl.includes('show intent')) {
          setOpenPanels(p => new Set([...p, 'intent']))
        }
        if (tl.includes('close floats') || tl.includes('close panels') || tl.includes('hide floats')) {
          setOpenPanels(new Set())
        }
        if (tl.includes('isolate') && selectedNode) {
          setIsolatedNode(prev => prev ? null : selectedNode.id)
        }
        if (tl.includes('reset graph') || tl.includes('show all nodes')) {
          setIsolatedNode(null)
          setSelectedNode(null)
        }
      }
    }
    window.addEventListener('corvus_ws', handler)
    return () => window.removeEventListener('corvus_ws', handler)
  }, [selectedNode])

  const toggle = (id: PanelId) => {
    setOpenPanels(p => {
      const next = new Set(p)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const closePanel = (id: PanelId) => {
    setOpenPanels(p => { const n = new Set(p); n.delete(id); return n })
  }

  return (
    <>
      {/* ── Toolbar shortcut row ── */}
      <div style={{
        position: 'fixed', bottom: 10, right: 10,
        display: 'flex', flexDirection: 'column', gap: 4,
        zIndex: 60,
      }}>
        <button
          onClick={() => toggle('neural3d')}
          style={fabBtn(openPanels.has('neural3d'), '#00D4FF')}
          title="Float 3D Neural Graph"
        >◈ 3D</button>
        <button
          onClick={() => toggle('ambient')}
          style={fabBtn(openPanels.has('ambient'), '#A855F7')}
          title="Ambient Genius Status"
        >
          ● AMB
          {ambientState?.active && (
            <span style={{ display: 'block', width: 6, height: 6, borderRadius: '50%', background: '#A855F7', margin: '0 auto' }} />
          )}
        </button>
        <button
          onClick={() => toggle('intent')}
          style={fabBtn(openPanels.has('intent'), '#FF6B00')}
          title="Intent Buffer"
        >⊕ INT</button>
        {voiceMode === 'silenced' && (
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 8, color: '#FF4444', textAlign: 'center', padding: '4px 2px', border: '1px solid #FF4444' }}>
            🔇 SHH
          </div>
        )}
      </div>

      {/* ── 3D Neural Graph floating panel ── */}
      {openPanels.has('neural3d') && (
        <FloatingPanel
          id="neural3d"
          title="NEURAL GRAPH 3D"
          defaultX={80} defaultY={80}
          defaultWidth={540}
          glassEffect
          onClose={() => closePanel('neural3d')}
        >
          <NeuralGraph3D
            nodes={neuralNodes}
            height={340}
            isolated={isolatedNode}
            onNodeClick={node => {
              setSelectedNode(node)
              setIsolatedNode(prev => prev === node.id ? null : node.id)
            }}
          />
          {selectedNode && (
            <div style={{
              marginTop: 8, padding: '6px 8px',
              background: 'rgba(0,212,255,0.06)',
              border: '1px solid rgba(0,212,255,0.2)',
              fontFamily: 'var(--font-mono)', fontSize: 10,
            }}>
              <div style={{ color: 'var(--cyan)', marginBottom: 2 }}>{selectedNode.label}</div>
              <div style={{ color: 'var(--text-dim)', fontSize: 9 }}>
                {selectedNode.type} · weight {selectedNode.weight.toFixed(2)} · {selectedNode.connections.length} links
              </div>
              <div style={{ display: 'flex', gap: 6, marginTop: 6 }}>
                <button
                  className="hud-btn"
                  style={{ fontSize: 8 }}
                  onClick={() => setIsolatedNode(prev => prev ? null : selectedNode.id)}
                >
                  {isolatedNode === selectedNode.id ? 'SHOW ALL' : 'ISOLATE'}
                </button>
                <button
                  className="hud-btn"
                  style={{ fontSize: 8 }}
                  onClick={() => send({ type: 'cortex_think', data: { query: selectedNode.label } })}
                >
                  THINK
                </button>
              </div>
            </div>
          )}
          <div style={{ marginTop: 8, fontFamily: 'var(--font-mono)', fontSize: 8, color: 'rgba(0,212,255,0.4)' }}>
            DRAG=ROTATE · SCROLL=ZOOM · CLICK=SELECT · "CORVUS isolate" to focus
          </div>
        </FloatingPanel>
      )}

      {/* ── Ambient Genius floating panel ── */}
      {openPanels.has('ambient') && (
        <FloatingPanel
          id="ambient"
          title="AMBIENT GENIUS"
          defaultX={window.innerWidth - 380} defaultY={100}
          defaultWidth={340}
          glassEffect
          onClose={() => closePanel('ambient')}
        >
          <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10 }}>
            <div style={{ display: 'flex', alignItems: 'center', gap: 8, marginBottom: 10 }}>
              <div style={{
                width: 8, height: 8, borderRadius: '50%',
                background: ambientState?.active ? '#A855F7' : 'rgba(255,255,255,0.15)',
                boxShadow: ambientState?.active ? '0 0 8px #A855F7' : 'none',
                animation: ambientState?.active ? 'pulse 2s infinite' : 'none',
              }} />
              <span style={{ color: ambientState?.active ? '#A855F7' : 'var(--text-dim)', flex: 1, fontFamily: 'var(--font-title)', fontSize: 9, letterSpacing: '0.15em' }}>
                {ambientState?.active ? 'COGNITION ACTIVE' : 'STANDBY'}
              </span>
              {ambientState?.idle_sec != null && (
                <span style={{ color: 'var(--text-dim)', fontSize: 8 }}>idle {ambientState.idle_sec}s</span>
              )}
            </div>
            {ambientState?.active && (
              <div style={{ color: 'var(--text-dim)', fontSize: 9, marginBottom: 8 }}>
                {ambientState.tasks_done ?? 0} background tasks completed
              </div>
            )}
            <div style={{ fontFamily: 'var(--font-title)', fontSize: 8, letterSpacing: '0.15em', color: 'var(--text-dim)', marginBottom: 6 }}>
              RECENT WORK
            </div>
            {ambientResults.length === 0 && (
              <div style={{ color: 'var(--text-dim)', fontSize: 9 }}>Waiting for idle period…</div>
            )}
            {ambientResults.slice(0, 8).map((r, i) => (
              <div key={i} style={{
                padding: '5px 0',
                borderBottom: '1px solid rgba(0,212,255,0.06)',
                color: 'var(--text)',
              }}>
                <div style={{ display: 'flex', justifyContent: 'space-between', marginBottom: 2 }}>
                  <span style={{ color: '#A855F7', fontSize: 8, textTransform: 'uppercase' }}>{r.task}</span>
                  <span style={{ color: 'var(--text-dim)', fontSize: 8 }}>#{r.tasks_done}</span>
                </div>
                <div style={{ fontSize: 9 }}>{r.result.slice(0, 80)}</div>
              </div>
            ))}
          </div>
        </FloatingPanel>
      )}

      {/* ── Intent Buffer floating panel ── */}
      {openPanels.has('intent') && (
        <FloatingPanel
          id="intent"
          title="INTENT BUFFER"
          defaultX={100} defaultY={window.innerHeight - 400}
          defaultWidth={320}
          glassEffect
          onClose={() => closePanel('intent')}
        >
          <IntentBufferView send={send} />
        </FloatingPanel>
      )}
    </>
  )
}

function IntentBufferView({ send }: { send: (msg: object) => void }) {
  const [ctx, setCtx] = useState<{
    context: string; task?: string; last_cmd?: string; last_voice?: string
  } | null>(null)

  useEffect(() => {
    send({ type: 'intent_context' })
    const id = setInterval(() => send({ type: 'intent_context' }), 10000)
    return () => clearInterval(id)
  }, [])

  useEffect(() => {
    const handler = (e: Event) => {
      const msg = (e as CustomEvent).detail
      if (msg.type === 'intent_context') setCtx(msg.data)
    }
    window.addEventListener('corvus_ws', handler)
    return () => window.removeEventListener('corvus_ws', handler)
  }, [])

  if (!ctx) return <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10, color: 'var(--text-dim)' }}>Loading...</div>

  return (
    <div style={{ fontFamily: 'var(--font-mono)', fontSize: 10 }}>
      {ctx.task && (
        <div style={{ marginBottom: 8, padding: '5px 8px', background: 'rgba(255,107,0,0.08)', border: '1px solid rgba(255,107,0,0.2)' }}>
          <div style={{ color: '#FF6B00', fontSize: 8, marginBottom: 2 }}>ACTIVE TASK</div>
          <div style={{ color: 'var(--text)' }}>{ctx.task}</div>
        </div>
      )}
      {ctx.last_voice && (
        <div style={{ marginBottom: 6 }}>
          <span style={{ color: 'var(--text-dim)', fontSize: 8 }}>LAST VOICE: </span>
          <span style={{ color: 'var(--text)' }}>{ctx.last_voice}</span>
        </div>
      )}
      {ctx.last_cmd && (
        <div style={{ marginBottom: 6 }}>
          <span style={{ color: 'var(--text-dim)', fontSize: 8 }}>LAST CMD: </span>
          <span style={{ color: '#00FF88' }}>{ctx.last_cmd}</span>
        </div>
      )}
      <div style={{ color: 'var(--text-dim)', fontSize: 8, marginTop: 8, whiteSpace: 'pre-wrap', lineHeight: 1.6 }}>
        {ctx.context || 'No context yet'}
      </div>
    </div>
  )
}

function fabBtn(active: boolean, color: string): React.CSSProperties {
  return {
    background: active ? `${color}22` : 'rgba(0,5,8,0.9)',
    border: `1px solid ${active ? color : 'rgba(0,212,255,0.2)'}`,
    color: active ? color : 'rgba(0,212,255,0.5)',
    fontFamily: 'var(--font-title)',
    fontSize: 8,
    letterSpacing: '0.1em',
    padding: '5px 8px',
    cursor: 'pointer',
    width: 52,
    textAlign: 'center',
    boxShadow: active ? `0 0 10px ${color}44` : 'none',
    transition: 'all 0.2s',
  }
}
