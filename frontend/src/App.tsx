import { useState, useRef, KeyboardEvent, useEffect, useMemo } from 'react'
import { useCorvus } from './hooks/useCorvus'

// JARVIS layout components
import { CoreOrb }      from './components/Jarvis/CoreOrb'
import { TopBar }       from './components/Jarvis/TopBar'
import { LeftHUD }      from './components/Jarvis/LeftHUD'
import { RightHUD }     from './components/Jarvis/RightHUD'
import { ObjectiveBar } from './components/Jarvis/ObjectiveBar'
import { LiveCaptions } from './components/Jarvis/LiveCaptions'

// Perception overlays (always-on, float above everything)
import HandTrackingOverlay from './components/Gesture/HandTrackingOverlay'
import AirMouseVisual      from './components/Gesture/AirMouseVisual'
import { WebcamFeed }      from './components/Vision/WebcamFeed'

// Dialogs
import { ConfirmationDialog } from './components/Authority/ConfirmationDialog'
import { BoostDialog }        from './components/CloudBoost/BoostDialog'
import { ProactiveAlert }     from './components/Alerts/ProactiveAlert'
import { TargetingOverlay }   from './components/Targeting/TargetingOverlay'
import { CodeChangePanel }    from './components/Code/CodeChangePanel'
import ObsidianBrain          from './components/Brain/ObsidianBrain'
import SpatialHUDManager      from './components/Spatial/SpatialHUDManager'

// Context panels (overlay on demand)
import { ActivityPanel }           from './components/Panels/ActivityPanel'
import { AnalysisPanel }           from './components/Panels/AnalysisPanel'
import { ScreenPanel }             from './components/Panels/ScreenPanel'
import { TerminalPanel }           from './components/Terminal/TerminalPanel'
import { BrowserPanel }            from './components/Browser/BrowserPanel'
import { MeetingPanel }            from './components/Meeting/MeetingPanel'
import { WritingPanel }            from './components/Writing/WritingPanel'
import { StudyPanel }              from './components/Study/StudyPanel'
import { GesturePanel }            from './components/Gesture/GesturePanel'
import { DesignIntelligencePanel } from './components/DesignIntel/DesignIntelligencePanel'
import { WorkflowPanel }           from './components/Workflow/WorkflowPanel'
import { SecondBrainPanel }        from './components/SecondBrain/SecondBrainPanel'
import { CortexPanel }             from './components/Cortex/CortexPanel'
import CognitiveOSPanel            from './components/CognitiveOS/CognitiveOSPanel'
import AirMousePanel               from './components/Gesture/AirMousePanel'
import { VoiceFingerprintPanel }   from './components/Voice/VoiceFingerprintPanel'

import './styles/corvus.css'
import './styles/jarvis.css'

type PanelId =
  | 'stream' | 'analysis' | 'screen' | 'terminal' | 'browser'
  | 'meeting' | 'writing' | 'study' | 'gesture' | 'design'
  | 'workflow' | 'brain' | 'cortex' | 'cogos' | 'airmouse' | 'voiceid'

const PANELS: { id: PanelId; label: string }[] = [
  { id: 'stream',   label: 'ACTIVITY STREAM' },
  { id: 'analysis', label: 'VISION ANALYSIS' },
  { id: 'screen',   label: 'SCREEN READER'   },
  { id: 'terminal', label: 'TERMINAL'        },
  { id: 'browser',  label: 'BROWSER'         },
  { id: 'meeting',  label: 'MEETING'         },
  { id: 'writing',  label: 'WRITING'         },
  { id: 'study',    label: 'STUDY MODE'      },
  { id: 'gesture',  label: 'GESTURE LEARNER' },
  { id: 'design',   label: 'DESIGN INTEL'    },
  { id: 'workflow', label: 'WORKFLOW'        },
  { id: 'brain',    label: 'SECOND BRAIN'    },
  { id: 'cortex',   label: 'NEURAL CORTEX'   },
  { id: 'cogos',    label: 'COGNITIVE OS'    },
  { id: 'airmouse', label: 'AIR MOUSE'       },
  { id: 'voiceid',  label: 'VOICE ID'        },
]

export default function App() {
  const corvus      = useCorvus()
  const [input,     setInput]     = useState('')
  const [activePanel, setActivePanel] = useState<PanelId | null>(null)
  const [menuOpen,  setMenuOpen]  = useState(false)
  const [cameraVisible,  setCameraVisible]  = useState(false)
  const [cameraExpanded, setCameraExpanded] = useState(false)
  const [brainOpen, setBrainOpen] = useState(false)
  const [targetingVisible, setTargetingVisible] = useState(false)
  const [latencyMs, setLatencyMs] = useState(0)

  const lastResponse = useMemo(
    () => [...corvus.messages].reverse().find(m => m.role === 'corvus'),
    [corvus.messages],
  )

  // Measure round-trip latency from last message pair
  useEffect(() => {
    const msgs = corvus.messages
    if (msgs.length < 2) return
    const last  = msgs[msgs.length - 1]
    const prev  = msgs[msgs.length - 2]
    if (last.role === 'corvus' && prev.role === 'user' && last.timestamp && prev.timestamp) {
      setLatencyMs(Math.round(
        (new Date(last.timestamp).getTime() - new Date(prev.timestamp).getTime())
      ))
    }
  }, [corvus.messages])

  const handleSend = () => {
    const text = input.trim()
    if (!text) return
    corvus.sendText(text)
    setInput('')
  }

  // Voice command panel routing
  useEffect(() => {
    const handler = (e: Event) => {
      const msg = (e as CustomEvent).detail
      if (msg.type === 'brain_open') setBrainOpen(true)
      if (msg.type === 'brain_close') setBrainOpen(false)
      if (msg.type === 'panel_open') {
        const id = msg.data?.panel as PanelId | undefined
        if (id) { setActivePanel(id); setMenuOpen(false) }
      }
      if (msg.type === 'panel_close') { setActivePanel(null); setMenuOpen(false) }
    }
    window.addEventListener('corvus_ws', handler)
    return () => window.removeEventListener('corvus_ws', handler)
  }, [])

  useEffect(() => {
    if (corvus.studyStatus?.active && activePanel !== 'study') setActivePanel('study')
  }, [corvus.studyStatus?.active])

  return (
    <div className="jarvis-root" data-state={corvus.state}>
      {/* ── Corner brackets ── */}
      <div className="jv-corner jv-tl" /><div className="jv-corner jv-tr" />
      <div className="jv-corner jv-bl" /><div className="jv-corner jv-br" />

      {/* ── Always-on overlays ── */}
      <HandTrackingOverlay enabled={corvus.handHudEnabled} debugMode={false} />
      <AirMouseVisual />
      <ProactiveAlert alerts={corvus.alerts} onDismiss={corvus.dismissAlert} />

      {/* ── TOP BAR ── */}
      <TopBar
        state={corvus.state}
        wsConnected={corvus.state !== 'offline'}
        cameraOn={cameraVisible}
        sttActive={corvus.state === 'listening'}
        llmModel={corvus.systemStats?.llm_model ?? 'llama3.2:3b'}
      />

      {/* ── MAIN 3-COLUMN GRID ── */}
      <div className="jarvis-main">
        <LeftHUD
          systemStats={corvus.systemStats}
          activities={corvus.activities}
          latencyMs={latencyMs}
        />

        {/* ── CENTER: Orb + live captions + camera pip ── */}
        <div className="jarvis-center">
          <CoreOrb state={corvus.state} />
          <LiveCaptions
            partialTranscript={corvus.partialTranscript}
            finalTranscript={corvus.transcript}
            state={corvus.state}
          />

          {/* Camera pip — click to expand, button to show/hide */}
          <div className="jv-cam-row">
            {cameraVisible ? (
              <div className={`jv-cam-pip ${cameraExpanded ? 'jv-cam-expanded' : 'jv-cam-small'}`}>
                <div className="jv-cam-video" onClick={() => setCameraExpanded(v => !v)}>
                  <WebcamFeed />
                </div>
                <div className="jv-cam-controls">
                  <button className="jv-cam-ctrl" onClick={() => setCameraExpanded(v => !v)} title="Expand/collapse">
                    {cameraExpanded ? '⊟' : '⊞'}
                  </button>
                  <button className="jv-cam-ctrl" onClick={() => { setCameraVisible(false); setCameraExpanded(false) }} title="Close">✕</button>
                </div>
              </div>
            ) : (
              <button className="jv-cam-toggle" onClick={() => setCameraVisible(true)}>◉ CAMERA</button>
            )}
          </div>
        </div>

        <RightHUD
          messages={corvus.messages}
          state={corvus.state}
          audioData={[]}
        />
      </div>

      {/* ── OBJECTIVE BAR ── */}
      <ObjectiveBar
        state={corvus.state}
        lastResponse={lastResponse}
        transcript={corvus.transcript}
        input={input}
        menuOpen={menuOpen}
        handHudEnabled={corvus.handHudEnabled}
        onInput={setInput}
        onSend={handleSend}
        onWake={corvus.wake}
        onSleep={corvus.sleep}
        onScan={() => corvus.triggerAnalysis()}
        onPanels={() => setMenuOpen(v => !v)}
        onToggleHands={corvus.toggleHandHud}
      />

      {/* ── PANEL MENU (dropdown) ── */}
      {menuOpen && (
        <div className="jv-panel-menu">
          {PANELS.map(p => (
            <button
              key={p.id}
              className={`jv-pmenu-btn ${activePanel === p.id ? 'active' : ''}`}
              onClick={() => { setActivePanel(prev => prev === p.id ? null : p.id); setMenuOpen(false) }}
            >
              {p.label}
            </button>
          ))}
        </div>
      )}

      {/* ── PANEL DRAWER (right-side overlay) ── */}
      {activePanel && (
        <div className="jv-drawer">
          <div className="jv-drawer-header">
            <span>{PANELS.find(p => p.id === activePanel)?.label}</span>
            <button onClick={() => setActivePanel(null)}>✕</button>
          </div>
          <div className="jv-drawer-body">
            {activePanel === 'stream' && (
              <div className="panel-scroll">
                {[...corvus.activities].reverse().map(e => (
                  <div key={e.id} className={`activity-entry type-${e.type}`}>
                    <span className="activity-time">{new Date(e.timestamp).toLocaleTimeString('en-GB', { hour12: false })}</span>
                    <span className="activity-content">{e.content}</span>
                  </div>
                ))}
              </div>
            )}
            {activePanel === 'analysis' && <AnalysisPanel analysis={corvus.analysis} />}
            {activePanel === 'screen' && (
              <ScreenPanel context={corvus.screenContext} onReadScreen={corvus.readScreen} monitorCount={corvus.screenContext?.monitors ?? 1} />
            )}
            {activePanel === 'terminal' && (
              <TerminalPanel history={corvus.terminalHistory} lastResult={corvus.lastTerminalResult} onRun={corvus.runTerminal} onCancel={corvus.cancelTerminal} />
            )}
            {activePanel === 'browser' && (
              <BrowserPanel action={corvus.browserAction} onExecute={corvus.browserExecute} onClose={corvus.browserClose} />
            )}
            {activePanel === 'meeting' && (
              <MeetingPanel meetingState={corvus.meetingState} onStart={corvus.startMeeting} onStop={corvus.stopMeeting} />
            )}
            {activePanel === 'writing' && (
              <WritingPanel styleUpdate={corvus.styleUpdate} lastResult={corvus.lastStyleResult} onIngestText={corvus.ingestStyleText} onIngestDoc={corvus.ingestStyleDoc} onHumanize={corvus.humanizeText} onGenerate={corvus.generateInStyle} onClear={corvus.clearStyleResult} />
            )}
            {activePanel === 'study' && (
              <StudyPanel studyStatus={corvus.studyStatus} currentPacket={corvus.currentPacket} studyAssist={corvus.studyAssist} musicResult={corvus.musicResult} musicStatus={corvus.musicStatus} onSetPacket={corvus.setStudyPacket} onStudyAsk={corvus.studyAsk} onMusicAsk={corvus.musicAsk} onMusicExercise={corvus.musicExercise} onMusicSetLevel={corvus.musicSetLevel} onAnalyzeSheetMusic={corvus.musicAnalyzeImage} onUpdateCompletion={corvus.updateStudyCompletion} />
            )}
            {activePanel === 'gesture' && (
              <GesturePanel gestureStatus={corvus.gestureStatus} trainingState={corvus.gestureTrainingState} onTrainStart={corvus.gestureTrainStart} onTrainCancel={corvus.gestureTrainCancel} onDelete={corvus.gestureDelete} onRefresh={corvus.gestureRefresh} />
            )}
            {activePanel === 'design' && (
              <DesignIntelligencePanel stats={corvus.designStats} lastResult={corvus.designLastResult} onSetProfile={corvus.setDesignProfile} onIngestScreenshot={corvus.ingestDesignScreenshot} onApplyIntent={corvus.applyDesignIntent} onCritique={corvus.requestDesignCritique} onExplain={corvus.explainDesignChoices} onAddRule={corvus.addDesignRule} onRefresh={corvus.refreshDesignStats} />
            )}
            {activePanel === 'workflow' && (
              <WorkflowPanel workflows={corvus.workflows} isRecording={corvus.workflowRecording} stepCount={corvus.workflowStepCount} lastResult={corvus.workflowLastResult} onStart={corvus.workflowStart} onSave={corvus.workflowSave} onCancel={corvus.workflowCancel} onReplay={corvus.workflowReplay} onDelete={corvus.workflowDelete} onRefresh={corvus.workflowRefresh} />
            )}
            {activePanel === 'brain' && (
              <SecondBrainPanel results={corvus.secondBrainResults} synthesis={corvus.secondBrainSynthesis} query={corvus.secondBrainQuery} status={corvus.secondBrainStatus} onSearch={corvus.secondBrainSearch} onRefreshStatus={corvus.secondBrainRefreshStatus} />
            )}
            {activePanel === 'cortex' && (
              <CortexPanel thought={corvus.cortexThought} stats={corvus.cortexStats} onThink={corvus.cortexThink} onObserve={corvus.cortexObserve} onRefreshStats={corvus.cortexRefreshStats} onSave={corvus.cortexSave} />
            )}
            {activePanel === 'cogos'    && <CognitiveOSPanel send={corvus.send} />}
            {activePanel === 'airmouse' && <AirMousePanel send={corvus.send} />}
            {activePanel === 'voiceid'  && <VoiceFingerprintPanel send={corvus.send} fingerprintStatus={corvus.fingerprintStatus} />}
          </div>
        </div>
      )}

      {/* ── Dialogs ── */}
      <TargetingOverlay visible={targetingVisible} onClose={() => setTargetingVisible(false)} onCaptureRegion={corvus.captureRegion} onCodeRequest={corvus.targetingCodeRequest} regionCapture={corvus.regionCapture} onClear={corvus.clearRegionCapture} />
      <ConfirmationDialog request={corvus.actionRequest} onConfirm={corvus.confirmAction} onCancel={corvus.cancelAction} />
      <BoostDialog request={corvus.boostRequest} boostActive={corvus.boostActive} secondsRemaining={corvus.boostSecondsRemaining} onApprove={corvus.approveBoost} onDeny={corvus.denyBoost} onRevoke={corvus.revokeBoost} />
      <CodeChangePanel change={corvus.lastCodeChange} pointedElement={corvus.pointedElement} workspace={corvus.workspace?.path ?? null} onSetWorkspace={corvus.setWorkspace} onDismiss={corvus.clearCodeChange} />
      <SpatialHUDManager neuralNodes={corvus.neuralNodes} send={corvus.send} />
      {brainOpen && <ObsidianBrain onClose={() => setBrainOpen(false)} />}
    </div>
  )
}
