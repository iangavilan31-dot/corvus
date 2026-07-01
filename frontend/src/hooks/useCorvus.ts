import { useState, useCallback, useRef } from 'react'
import {
  CorvusState, VisionAnalysis, ActivityEntry, ConversationMessage,
  NeuralNode, WsMessage, GestureEvent, AlertEvent,
  ScreenContext, MemoryResult, PointerElement, CodeChangeResult, WorkspaceInfo,
  PostureState, TerminalResult, BrowserActionResult, ScanResult,
  MeetingStateData, StyleUpdate, StyleResult, CognitiveStateData, SystemStats,
  ActionRequestData, GestureStatus, GestureTrainingState,
  StudyStatusData, StudyPacketData, MusicTheoryResult, MusicTheoryStatus,
  DesignIntelligenceStats, DesignIntelligenceResult,
  ClipboardEventData, VideoNoteData, WorkflowInfo, WorkflowResult,
  SecondBrainSearchResult, SecondBrainStatus, ProductivitySummary, RegionCapture,
  CortexThought, CortexStats,
} from '../types/corvus'
import { useWebSocket } from './useWebSocket'

// Date.now() alone collides when two messages land in the same millisecond
// (e.g. final transcript + locally-added user message) → duplicate React keys.
let _msgSeq = 0
const nextMsgId = (prefix: string) => `${prefix}-${Date.now()}-${++_msgSeq}`

export interface CorvusStore {
  state: CorvusState
  statusMessage: string
  analysis: VisionAnalysis | null
  activities: ActivityEntry[]
  messages: ConversationMessage[]
  neuralNodes: NeuralNode[]
  transcript: string
  partialTranscript: string
  lastGesture: GestureEvent | null
  alerts: AlertEvent[]
  screenContext: ScreenContext | null
  memoryResults: MemoryResult[]
  pointedElement: PointerElement | null
  lastCodeChange: CodeChangeResult | null
  workspace: WorkspaceInfo | null
  boostRequest: { reason: string } | null
  boostActive: boolean
  boostSecondsRemaining: number
  // New integrations
  postureState: PostureState | null
  terminalHistory: TerminalResult[]
  lastTerminalResult: TerminalResult | null
  browserAction: BrowserActionResult | null
  lastScan: ScanResult | null
  meetingState: MeetingStateData | null
  styleUpdate: StyleUpdate | null
  lastStyleResult: StyleResult | null
  cognitiveState: CognitiveStateData | null
  systemStats: SystemStats | null
  // Authority
  actionRequest: ActionRequestData | null
  // Gesture learner
  gestureStatus: GestureStatus | null
  gestureTrainingState: GestureTrainingState | null
  // Study mode
  studyStatus: StudyStatusData | null
  currentPacket: StudyPacketData | null
  studyAssist: string
  // Music theory
  musicResult: MusicTheoryResult | null
  musicStatus: MusicTheoryStatus | null
  // Design intelligence
  designStats: DesignIntelligenceStats | null
  designLastResult: DesignIntelligenceResult | null
  // Clipboard
  lastClipboard: ClipboardEventData | null
  // Video intelligence
  lastVideoNote: VideoNoteData | null
  // Workflow
  workflowRecording: boolean
  workflowStepCount: number
  workflowLastResult: WorkflowResult | null
  workflows: WorkflowInfo[]
  // Second brain
  secondBrainResults: SecondBrainSearchResult[]
  secondBrainSynthesis: string
  secondBrainQuery: string
  secondBrainStatus: SecondBrainStatus | null
  // Productivity
  productivityToday: ProductivitySummary | null
  productivityWeek: { days: ProductivitySummary[]; avg_focus: number; total_commits: number } | null
  // Targeting overlay
  regionCapture: RegionCapture | null
  // Neural cortex
  cortexThought: CortexThought | null
  cortexStats: CortexStats | null
  approveBoost: () => void
  denyBoost: () => void
  revokeBoost: () => void
  sendText: (text: string) => void
  triggerAnalysis: () => void
  readScreen: (monitor?: number) => void
  searchMemory: (query: string) => void
  dismissAlert: (id: string) => void
  setWorkspace: (path: string) => void
  identifyElement: () => void
  sendCodeRequest: (intent: string) => void
  clearCodeChange: () => void
  wake: () => void
  sleep: () => void
  // Terminal
  runTerminal: (command: string, confirmed?: boolean) => void
  cancelTerminal: () => void
  // Browser
  browserExecute: (intent: string) => void
  browserClose: () => void
  // Scanner
  scanDocument: () => void
  clearScan: () => void
  // Meeting
  startMeeting: (title?: string) => void
  stopMeeting: () => void
  // Writing style
  ingestStyleText: (text: string) => void
  ingestStyleDoc: (url: string) => void
  humanizeText: (text: string, context?: string) => void
  generateInStyle: (topic: string, length?: string) => void
  clearStyleResult: () => void
  // Authority
  confirmAction: () => void
  cancelAction: () => void
  // Gesture learner
  gestureTrainStart: (command: string, name: string) => void
  gestureTrainCancel: () => void
  gestureDelete: (command: string) => void
  gestureRefresh: () => void
  // Study mode
  setStudyPacket: (name: string, subject: string) => void
  studyAsk: (question: string) => void
  updateStudyCompletion: (pct: number) => void
  // Music theory
  musicAsk: (question: string, level?: string) => void
  musicExercise: (concept: string) => void
  musicSetLevel: (level: string) => void
  musicAnalyzeImage: () => void
  musicEarTraining: (type: string, count?: number) => void
  // Design intelligence
  setDesignProfile: (profile: string) => void
  ingestDesignScreenshot: () => void
  applyDesignIntent: (intent: string) => void
  requestDesignCritique: () => void
  explainDesignChoices: () => void
  addDesignRule: (rule: string) => void
  refreshDesignStats: () => void
  // Workflow
  workflowStart: () => void
  workflowSave: (name: string, description: string) => void
  workflowCancel: () => void
  workflowReplay: (name: string) => void
  workflowDelete: (name: string) => void
  workflowRefresh: () => void
  // Second brain
  secondBrainSearch: (query: string) => void
  secondBrainRefreshStatus: () => void
  // Productivity
  productivityGetToday: () => void
  productivityGetWeek: () => void
  // Targeting overlay
  captureRegion: (xPct: number, yPct: number, wPct: number, hPct: number, monitor?: number) => void
  targetingCodeRequest: (intent: string, elementContext: string) => void
  clearRegionCapture: () => void
  // Neural cortex
  cortexThink: (query: string) => void
  cortexObserve: (text: string) => void
  cortexRefreshStats: () => void
  cortexSave: () => void
  // Hand tracking
  handHudEnabled: boolean
  toggleHandHud: (enabled?: boolean) => void
  // Voice fingerprint
  fingerprintStatus: { enrolled: boolean; engine: string; threshold: number; last_score: number; last_reject: boolean } | null
  // Camera
  cameraAvailable: boolean
  // Raw send (for panels that need direct WS access)
  send: (msg: object) => void
}

export function useCorvus(): CorvusStore {
  const [state, setState] = useState<CorvusState>('offline')
  const [statusMessage, setStatusMessage] = useState('')
  const [analysis, setAnalysis] = useState<VisionAnalysis | null>(null)
  const [activities, setActivities] = useState<ActivityEntry[]>([])
  const [messages, setMessages] = useState<ConversationMessage[]>([])
  const [neuralNodes, setNeuralNodes] = useState<NeuralNode[]>([])
  const [transcript, setTranscript] = useState('')
  const [partialTranscript, setPartialTranscript] = useState('')
  const [lastGesture, setLastGesture] = useState<GestureEvent | null>(null)
  const [activeAlerts, setActiveAlerts] = useState<AlertEvent[]>([])
  const [screenContext, setScreenContext] = useState<ScreenContext | null>(null)
  const [memoryResults, setMemoryResults] = useState<MemoryResult[]>([])
  const [pointedElement, setPointedElement] = useState<PointerElement | null>(null)
  const [lastCodeChange, setLastCodeChange] = useState<CodeChangeResult | null>(null)
  const [workspace, setWorkspaceInfo] = useState<WorkspaceInfo | null>(null)
  const [boostRequest, setBoostRequest] = useState<{ reason: string } | null>(null)
  const [boostActive, setBoostActive] = useState(false)
  const [boostSecondsRemaining, setBoostSecondsRemaining] = useState(0)
  const [postureState, setPostureState] = useState<PostureState | null>(null)
  const [terminalHistory, setTerminalHistory] = useState<TerminalResult[]>([])
  const [lastTerminalResult, setLastTerminalResult] = useState<TerminalResult | null>(null)
  const [browserAction, setBrowserAction] = useState<BrowserActionResult | null>(null)
  const [lastScan, setLastScan] = useState<ScanResult | null>(null)
  const [meetingState, setMeetingState] = useState<MeetingStateData | null>(null)
  const [styleUpdate, setStyleUpdate] = useState<StyleUpdate | null>(null)
  const [lastStyleResult, setLastStyleResult] = useState<StyleResult | null>(null)
  const [cognitiveState, setCognitiveState] = useState<CognitiveStateData | null>(null)
  const [systemStats, setSystemStats] = useState<SystemStats | null>(null)
  const [actionRequest, setActionRequest] = useState<ActionRequestData | null>(null)
  const [gestureStatus, setGestureStatus] = useState<GestureStatus | null>(null)
  const [gestureTrainingState, setGestureTrainingState] = useState<GestureTrainingState | null>(null)
  const [studyStatus, setStudyStatus] = useState<StudyStatusData | null>(null)
  const [currentPacket, setCurrentPacket] = useState<StudyPacketData | null>(null)
  const [studyAssist, setStudyAssist] = useState('')
  const [musicResult, setMusicResult] = useState<MusicTheoryResult | null>(null)
  const [musicStatus, setMusicStatus] = useState<MusicTheoryStatus | null>(null)
  const [designStats, setDesignStats] = useState<DesignIntelligenceStats | null>(null)
  const [designLastResult, setDesignLastResult] = useState<DesignIntelligenceResult | null>(null)
  const [lastClipboard, setLastClipboard] = useState<ClipboardEventData | null>(null)
  const [lastVideoNote, setLastVideoNote] = useState<VideoNoteData | null>(null)
  const [workflowRecording, setWorkflowRecording] = useState(false)
  const [workflowStepCount, setWorkflowStepCount] = useState(0)
  const [workflowLastResult, setWorkflowLastResult] = useState<WorkflowResult | null>(null)
  const [workflows, setWorkflows] = useState<WorkflowInfo[]>([])
  const [secondBrainResults, setSecondBrainResults] = useState<SecondBrainSearchResult[]>([])
  const [secondBrainSynthesis, setSecondBrainSynthesis] = useState('')
  const [secondBrainQuery, setSecondBrainQuery] = useState('')
  const [secondBrainStatus, setSecondBrainStatus] = useState<SecondBrainStatus | null>(null)
  const [productivityToday, setProductivityToday] = useState<ProductivitySummary | null>(null)
  const [productivityWeek, setProductivityWeek] = useState<{ days: ProductivitySummary[]; avg_focus: number; total_commits: number } | null>(null)
  const [regionCapture, setRegionCapture] = useState<RegionCapture | null>(null)
  const [cortexThought, setCortexThought] = useState<CortexThought | null>(null)
  const [cortexStats, setCortexStats] = useState<CortexStats | null>(null)
  const [handHudEnabled, setHandHudEnabled] = useState(false)
  const [fingerprintStatus, setFingerprintStatus] = useState<{ enrolled: boolean; engine: string; threshold: number; last_score: number; last_reject: boolean } | null>(null)
  const [cameraAvailable, setCameraAvailable] = useState(false)
  const boostTickRef = useRef<ReturnType<typeof setInterval>>()
  const postureThrottle = useRef(0)

  const handleMessage = useCallback((msg: WsMessage) => {
    switch (msg.type) {
      case 'status':
        setState(msg.data.state)
        setStatusMessage(msg.data.message ?? '')
        if (msg.data.state !== 'listening') setPartialTranscript('')
        break

      case 'analysis':
        setAnalysis(msg.data)
        break

      case 'activity':
        setActivities(prev => {
          const next = [...prev, msg.data]
          return next.length > 300 ? next.slice(next.length - 300) : next
        })
        break

      case 'response':
        setMessages(prev => {
          const exists = prev.find(m => m.id === msg.data.id)
          if (exists) return prev.map(m => m.id === msg.data.id ? { ...m, ...msg.data } : m)
          return [...prev, msg.data].slice(-100)
        })
        break

      case 'neural_update':
        setNeuralNodes(msg.data.nodes)
        break

      case 'partial_transcript':
        setPartialTranscript(msg.data.text)
        break

      case 'transcript':
        setPartialTranscript('')  // clear partial when final arrives
        setTranscript(msg.data.final ? '' : msg.data.text)
        if (msg.data.final && msg.data.text) {
          setMessages(prev => [...prev, {
            id: nextMsgId('user'),
            role: 'user' as const,
            content: msg.data.text,
            timestamp: new Date().toISOString(),
          }].slice(-100))
        }
        break

      case 'gesture':
        setLastGesture(msg.data)
        setTimeout(() => setLastGesture(null), 3000)
        break

      case 'alert':
        setActiveAlerts(prev => {
          const now = Date.now()
          // Drop duplicate message within 30 seconds
          const isDupe = prev.some(
            a => a.message === msg.data.message &&
                 now - new Date(a.timestamp).getTime() < 30000
          )
          if (isDupe) return prev
          return [msg.data, ...prev].slice(0, 3)
        })
        break

      case 'screen_context':
        setScreenContext(msg.data)
        break

      case 'memory_result':
        setMemoryResults(msg.data.results)
        break

      case 'pointer_element':
        setPointedElement(msg.data)
        break

      case 'code_change':
        setLastCodeChange(msg.data)
        break

      case 'workspace':
        setWorkspaceInfo(msg.data)
        break

      case 'cloud_boost_request':
        setBoostRequest(msg.data)
        break

      case 'cloud_boost_active':
        setBoostRequest(null)
        setBoostActive(true)
        setBoostSecondsRemaining(msg.data.seconds_remaining)
        clearInterval(boostTickRef.current)
        boostTickRef.current = setInterval(() => {
          setBoostSecondsRemaining(s => {
            if (s <= 1) { clearInterval(boostTickRef.current); return 0 }
            return s - 1
          })
        }, 1000)
        break

      case 'cloud_boost_warning':
        setBoostSecondsRemaining(msg.data.seconds_remaining)
        break

      case 'cloud_boost_expired':
        setBoostActive(false)
        setBoostSecondsRemaining(0)
        setBoostRequest(null)
        clearInterval(boostTickRef.current)
        break

      case 'posture_update': {
        const now = Date.now()
        if (now - postureThrottle.current < 3000) break
        postureThrottle.current = now
        setPostureState(msg.data)
        break
      }

      case 'terminal_result':
        setLastTerminalResult(msg.data)
        setTerminalHistory(prev => [...prev, msg.data].slice(-50))
        break

      case 'browser_action':
        setBrowserAction(msg.data)
        break

      case 'scan_result':
        setLastScan(msg.data)
        break

      case 'meeting_state':
        setMeetingState(msg.data)
        break

      case 'style_update':
        setStyleUpdate(msg.data)
        break

      case 'style_result':
        setLastStyleResult(msg.data)
        break

      case 'cognitive_state':
        setCognitiveState(msg.data)
        break

      case 'system_stats':
        setSystemStats(msg.data)
        break

      case 'action_request':
        setActionRequest(msg.data)
        break

      case 'action_result':
      case 'action_cancelled':
      case 'action_timeout':
        setActionRequest(null)
        break

      case 'gesture_training_state':
        setGestureTrainingState(msg.data)
        if (msg.data.phase === 'cancelled' || msg.data.phase === 'complete') {
          setTimeout(() => setGestureTrainingState(null), 3000)
        }
        break

      case 'gesture_status':
        setGestureStatus(msg.data)
        break

      case 'study_mode_enter':
        setStudyStatus(prev => ({ ...prev ?? { active: false, physical_signals: 0, digital_signals: 0 }, active: true }))
        break

      case 'study_mode_exit':
        setStudyStatus(prev => ({ ...prev ?? { active: false, physical_signals: 0, digital_signals: 0 }, active: false }))
        break

      case 'study_packet':
        setCurrentPacket(msg.data)
        break

      case 'study_status':
        setStudyStatus(msg.data)
        setCurrentPacket(msg.data.session?.current_packet ?? null)
        break

      case 'study_assist':
        setStudyAssist(msg.data.text)
        break

      case 'music_theory_result':
        setMusicResult(msg.data)
        break

      case 'music_theory_status':
        setMusicStatus(msg.data)
        break

      case 'design_intelligence_stats':
        setDesignStats(msg.data)
        break

      case 'design_intelligence_result':
        setDesignLastResult(msg.data)
        break

      case 'clipboard_event':
        setLastClipboard(msg.data)
        break

      case 'video_note_ready':
        setLastVideoNote(msg.data)
        break

      case 'workflow_state':
        setWorkflowRecording(msg.data.recording)
        setWorkflowStepCount(msg.data.step_count)
        break

      case 'workflow_list':
        setWorkflows(msg.data.workflows)
        break

      case 'workflow_result':
        setWorkflowLastResult(msg.data)
        setWorkflowRecording(false)
        break

      case 'second_brain_result':
        setSecondBrainResults(msg.data.results)
        setSecondBrainSynthesis(msg.data.synthesis)
        setSecondBrainQuery(msg.data.query)
        break

      case 'second_brain_status':
        setSecondBrainStatus(msg.data)
        break

      case 'productivity_summary':
        setProductivityToday(msg.data)
        break

      case 'productivity_week':
        setProductivityWeek(msg.data)
        break

      case 'region_captured':
        setRegionCapture(msg.data)
        break

      case 'cortex_thought':
        setCortexThought(msg.data)
        break

      case 'cortex_stats':
        setCortexStats(msg.data)
        break

      case 'hand_tracking_hud':
        setHandHudEnabled(msg.data.enabled)
        break

      case 'voice_fingerprint_status':
        setFingerprintStatus(msg.data)
        break

      case 'voice_fingerprint_enrolled':
        if (msg.data.enrolled !== undefined) {
          setFingerprintStatus({
            enrolled: msg.data.enrolled ?? false,
            engine: msg.data.engine ?? '',
            threshold: msg.data.threshold ?? 0.72,
            last_score: 1,
            last_reject: false,
          })
        }
        break

      case 'camera_status':
        setCameraAvailable(msg.data.available)
        break
    }
  }, [])

  const { send } = useWebSocket(handleMessage)

  const sendText = useCallback((text: string) => {
    if (!text.trim()) return
    setMessages(prev => [...prev, {
      id: nextMsgId('user'),
      role: 'user' as const,
      content: text,
      timestamp: new Date().toISOString(),
    }].slice(-100))
    send({ type: 'user_input', data: { text } })
  }, [send])

  const triggerAnalysis = useCallback(() => send({ type: 'trigger_analysis', data: {} }), [send])
  const readScreen = useCallback((monitor = 0) => send({ type: 'read_screen', data: { monitor } }), [send])
  const searchMemory = useCallback((query: string) => send({ type: 'memory_search', data: { query } }), [send])
  const wake = useCallback(() => send({ type: 'wake', data: {} }), [send])
  const sleep = useCallback(() => send({ type: 'sleep', data: {} }), [send])
  const dismissAlert = useCallback((id: string) => setActiveAlerts(prev => prev.filter(a => a.id !== id)), [])
  const approveBoost = useCallback(() => { send({ type: 'cloud_boost_approve', data: {} }); setBoostRequest(null) }, [send])
  const denyBoost = useCallback(() => { send({ type: 'cloud_boost_deny', data: {} }); setBoostRequest(null) }, [send])
  const revokeBoost = useCallback(() => { send({ type: 'cloud_boost_revoke', data: {} }); setBoostActive(false) }, [send])
  const setWorkspace = useCallback((path: string) => send({ type: 'set_workspace', data: { path } }), [send])
  const identifyElement = useCallback(() => send({ type: 'identify_element', data: {} }), [send])
  const sendCodeRequest = useCallback((intent: string) => send({ type: 'code_request', data: { intent } }), [send])
  const clearCodeChange = useCallback(() => { setLastCodeChange(null); setPointedElement(null) }, [])

  const runTerminal = useCallback((command: string, confirmed = false) => {
    send({ type: 'terminal_run', data: { command, confirmed } })
  }, [send])
  const cancelTerminal = useCallback(() => send({ type: 'terminal_cancel', data: {} }), [send])

  const browserExecute = useCallback((intent: string) => send({ type: 'browser_execute', data: { intent } }), [send])
  const browserClose = useCallback(() => send({ type: 'browser_close', data: {} }), [send])

  const scanDocument = useCallback(() => send({ type: 'scan_document', data: {} }), [send])
  const clearScan = useCallback(() => setLastScan(null), [])

  const startMeeting = useCallback((title = '') => send({ type: 'meeting_start', data: { title } }), [send])
  const stopMeeting = useCallback(() => send({ type: 'meeting_stop', data: {} }), [send])

  const ingestStyleText = useCallback((text: string) => send({ type: 'style_ingest_text', data: { text } }), [send])
  const ingestStyleDoc = useCallback((url: string) => send({ type: 'style_ingest_doc', data: { url } }), [send])
  const humanizeText = useCallback((text: string, context = '') => send({ type: 'style_humanize', data: { text, context } }), [send])
  const generateInStyle = useCallback((topic: string, length = 'medium') => send({ type: 'style_generate', data: { topic, length } }), [send])
  const clearStyleResult = useCallback(() => setLastStyleResult(null), [])

  // Authority
  const confirmAction = useCallback(() => send({ type: 'action_confirm', data: {} }), [send])
  const cancelAction = useCallback(() => { send({ type: 'action_cancel', data: {} }); setActionRequest(null) }, [send])

  // Gesture learner
  const gestureTrainStart = useCallback((command: string, name: string) => {
    send({ type: 'gesture_train_start', data: { command, name } })
  }, [send])
  const gestureTrainCancel = useCallback(() => send({ type: 'gesture_train_cancel', data: {} }), [send])
  const gestureDelete = useCallback((command: string) => send({ type: 'gesture_delete', data: { command } }), [send])
  const gestureRefresh = useCallback(() => send({ type: 'gesture_status', data: {} }), [send])

  // Study mode
  const setStudyPacket = useCallback((name: string, subject: string) => {
    send({ type: 'study_set_packet', data: { name, subject } })
  }, [send])
  const studyAsk = useCallback((question: string) => send({ type: 'study_ask', data: { question } }), [send])
  const updateStudyCompletion = useCallback((pct: number) => {
    send({ type: 'study_update_completion', data: { percent: pct } })
  }, [send])

  // Music theory
  const musicAsk = useCallback((question: string, level = '') => {
    send({ type: 'music_theory_ask', data: { question, level } })
  }, [send])
  const musicExercise = useCallback((concept: string) => {
    send({ type: 'music_theory_exercise', data: { concept } })
  }, [send])
  const musicSetLevel = useCallback((level: string) => {
    send({ type: 'music_theory_set_level', data: { level } })
    send({ type: 'music_theory_status', data: {} })
  }, [send])
  const musicAnalyzeImage = useCallback(() => send({ type: 'music_theory_image', data: {} }), [send])
  const musicEarTraining = useCallback((type: string, count = 5) => {
    send({ type: 'music_theory_ear_training', data: { type, count } })
  }, [send])

  // Design intelligence
  const setDesignProfile = useCallback((profile: string) => {
    send({ type: 'design_profile_set', data: { profile } })
    send({ type: 'design_intelligence_status', data: {} })
  }, [send])
  const ingestDesignScreenshot = useCallback(() => send({ type: 'design_ingest_vision_board', data: {} }), [send])
  const applyDesignIntent = useCallback((intent: string) => send({ type: 'design_apply_intent', data: { intent } }), [send])
  const requestDesignCritique = useCallback(() => send({ type: 'design_critique_request', data: {} }), [send])
  const explainDesignChoices = useCallback(() => send({ type: 'design_explain', data: {} }), [send])
  const addDesignRule = useCallback((rule: string) => send({ type: 'design_memory_add_rule', data: { rule } }), [send])
  const refreshDesignStats = useCallback(() => send({ type: 'design_intelligence_status', data: {} }), [send])

  // Workflow
  const workflowStart = useCallback(() => send({ type: 'workflow_start', data: {} }), [send])
  const workflowSave = useCallback((name: string, description: string) => {
    send({ type: 'workflow_save', data: { name, description } })
  }, [send])
  const workflowCancel = useCallback(() => send({ type: 'workflow_cancel', data: {} }), [send])
  const workflowReplay = useCallback((name: string) => send({ type: 'workflow_replay', data: { name } }), [send])
  const workflowDelete = useCallback((name: string) => send({ type: 'workflow_delete', data: { name } }), [send])
  const workflowRefresh = useCallback(() => send({ type: 'workflow_list', data: {} }), [send])

  // Second brain
  const secondBrainSearch = useCallback((query: string) => {
    send({ type: 'second_brain_search', data: { query } })
  }, [send])
  const secondBrainRefreshStatus = useCallback(() => send({ type: 'second_brain_status', data: {} }), [send])

  // Productivity
  const productivityGetToday = useCallback(() => send({ type: 'productivity_today', data: {} }), [send])
  const productivityGetWeek = useCallback(() => send({ type: 'productivity_week', data: {} }), [send])

  // Targeting overlay
  const captureRegion = useCallback((xPct: number, yPct: number, wPct: number, hPct: number, monitor = 0) => {
    send({ type: 'screen_region_capture', data: { x_pct: xPct, y_pct: yPct, w_pct: wPct, h_pct: hPct, monitor } })
  }, [send])
  const targetingCodeRequest = useCallback((intent: string, elementContext: string) => {
    send({ type: 'targeting_code_request', data: { intent, element_context: elementContext } })
  }, [send])
  const clearRegionCapture = useCallback(() => setRegionCapture(null), [])

  // Neural cortex
  const cortexThink = useCallback((query: string) => send({ type: 'cortex_think', data: { query } }), [send])
  const cortexObserve = useCallback((text: string) => send({ type: 'cortex_observe', data: { text } }), [send])
  const cortexRefreshStats = useCallback(() => send({ type: 'cortex_stats', data: {} }), [send])
  const cortexSave = useCallback(() => send({ type: 'cortex_save', data: {} }), [send])

  // Hand tracking
  const toggleHandHud = useCallback((enabled?: boolean) => {
    const next = enabled ?? !handHudEnabled
    setHandHudEnabled(next)
    send({ type: 'hand_tracking_toggle', data: { enabled: next } })
  }, [handHudEnabled, send])

  return {
    state, statusMessage,
    analysis, activities, messages, neuralNodes, transcript, partialTranscript,
    lastGesture, alerts: activeAlerts, screenContext, memoryResults,
    pointedElement, lastCodeChange, workspace,
    boostRequest, boostActive, boostSecondsRemaining,
    postureState, terminalHistory, lastTerminalResult,
    browserAction, lastScan, meetingState, styleUpdate, lastStyleResult,
    cognitiveState, systemStats,
    actionRequest, gestureStatus, gestureTrainingState,
    studyStatus, currentPacket, studyAssist,
    musicResult, musicStatus,
    designStats, designLastResult,
    lastClipboard, lastVideoNote,
    workflowRecording, workflowStepCount, workflowLastResult, workflows,
    secondBrainResults, secondBrainSynthesis, secondBrainQuery, secondBrainStatus,
    productivityToday, productivityWeek,
    regionCapture,
    cortexThought, cortexStats,
    send, sendText, triggerAnalysis, readScreen, searchMemory,
    dismissAlert, setWorkspace, identifyElement, sendCodeRequest,
    clearCodeChange, approveBoost, denyBoost, revokeBoost, wake, sleep,
    runTerminal, cancelTerminal,
    browserExecute, browserClose,
    scanDocument, clearScan,
    startMeeting, stopMeeting,
    ingestStyleText, ingestStyleDoc, humanizeText, generateInStyle, clearStyleResult,
    confirmAction, cancelAction,
    gestureTrainStart, gestureTrainCancel, gestureDelete, gestureRefresh,
    setStudyPacket, studyAsk, updateStudyCompletion,
    musicAsk, musicExercise, musicSetLevel, musicAnalyzeImage, musicEarTraining,
    setDesignProfile, ingestDesignScreenshot, applyDesignIntent,
    requestDesignCritique, explainDesignChoices, addDesignRule, refreshDesignStats,
    workflowStart, workflowSave, workflowCancel, workflowReplay, workflowDelete, workflowRefresh,
    secondBrainSearch, secondBrainRefreshStatus,
    productivityGetToday, productivityGetWeek,
    captureRegion, targetingCodeRequest, clearRegionCapture,
    cortexThink, cortexObserve, cortexRefreshStats, cortexSave,
    handHudEnabled, toggleHandHud,
    fingerprintStatus,
    cameraAvailable,
  }
}

