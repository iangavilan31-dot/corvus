export type CorvusState = 'idle' | 'listening' | 'processing' | 'speaking' | 'analyzing' | 'offline'

export interface VisionAnalysis {
  objects: DetectedObject[]
  hands: { detected: boolean; count: number; activity: string }
  user_activity: string
  context: string
  mood: string
  suggestions: string[]
  timestamp: string
}

export interface DetectedObject {
  name: string
  confidence: number
  position?: { x: number; y: number; w: number; h: number }
  description?: string
}

export interface ActivityEntry {
  id: string
  timestamp: string
  type: 'observation' | 'conversation' | 'object' | 'system' | 'analysis'
  content: string
  metadata?: Record<string, unknown>
}

export interface ConversationMessage {
  id: string
  role: 'user' | 'corvus'
  content: string
  timestamp: string
  audioUrl?: string
}

export interface NeuralNode {
  id: string
  label: string
  type: 'memory' | 'object' | 'activity' | 'conversation' | 'insight'
  weight: number
  timestamp: string
  connections: string[]
}

export interface Annotation {
  type: 'reticle' | 'label' | 'scan' | 'highlight'
  x: number
  y: number
  w?: number
  h?: number
  label?: string
  color?: string
}

export interface GestureEvent {
  gesture: string
  action: string
  timestamp: string
}

export interface AlertEvent {
  id: string
  message: string
  priority: 'low' | 'medium' | 'high'
  timestamp: string
}

export interface ScreenContext {
  active_app: string
  open_apps: string[]
  monitors: number
  content_summary: string
  current_task: string
  browser_url?: string
  notable_text?: string[]
  timestamp: string
  monitor_index?: number
}

export interface MemoryResult {
  content: string
  metadata: Record<string, string>
  distance: number
}

export interface PointerElement {
  element: string
  element_type: string
  description: string
  location: string
  css_hints: string[]
  text_content: string
  confidence: number
  critique_context?: string
}

export interface CodeChange {
  file: string
  description: string
  find: string
  replace: string
}

export interface CodeChangeResult {
  changes: CodeChange[]
  new_files: Array<{ file: string; content: string; description: string }>
  summary: string
  commands: string[]
  applied: CodeChange[]
  errors: string[]
  timestamp: string
}

export interface WorkspaceInfo {
  path: string
  project_type: string
  file_count: number
  files: string[]
}

export interface PostureState {
  score: number
  posture_label: 'GOOD' | 'FAIR' | 'POOR'
  fatigue_label: 'ALERT' | 'TIRED' | 'FATIGUED'
  shoulder_angle: number
  head_tilt: number
  blink_rate: number
  eye_strain_risk: boolean
}

export interface TerminalResult {
  command: string
  stdout: string
  stderr: string
  returncode: number
  duration: number
  success: boolean
  requires_confirm: string
  working_dir: string
}

export interface BrowserActionResult {
  intent: string
  action_taken: string
  url: string
  screenshot_b64: string | null
  success: boolean
  error: string
}

export interface ScanResult {
  warped_image_b64: string | null
  extracted_text: string
  summary: string
  obsidian_path: string
  success: boolean
  error: string
}

export interface MeetingStateData {
  active: boolean
  title?: string
  obsidian_path?: string
}

export interface StyleUpdate {
  sample_count: number
  status: string
}

export interface StyleResult {
  original: string
  rewritten: string
  analysis: {
    risk_score: number
    ai_tells_found: string[]
    avg_sentence_length: number
    sentence_variety: number
    assessment: string
  }
}

export interface ActionRequestData {
  action_type: string
  description: string
  level: number
  level_label: string
  reversible: boolean
  needs_confirmation: boolean
}

export interface ActionResultData {
  success: boolean
  action_type: string
  description: string
  output: string
  error: string
  requires_confirmation: boolean
}

export interface GestureTrainingState {
  phase: 'countdown' | 'recording' | 'complete' | 'cancelled'
  command?: string
  count?: number
  frames_captured?: number
  frames_needed?: number
  name?: string
  sample_count?: number
}

export interface GestureStatus {
  available: boolean
  gesture_count: number
  training_mode: boolean
  recording: boolean
  gestures: Array<{ name: string; command: string; samples: number }>
}

export interface StudyPacketData {
  name: string
  subject: string
  packet_type: string
  pages_seen: number
  completion_pct: number
  duration_minutes: number
}

export interface StudyStatusData {
  active: boolean
  physical_signals: number
  digital_signals: number
  session?: {
    duration_minutes: number
    packet_count: number
    current_packet: StudyPacketData | null
  }
}

export interface MusicTheoryResult {
  question: string
  answer: string
}

export interface MusicTheoryCheckResult {
  correct: boolean | null
  score?: number
  feedback: string
  correct_answer?: string
  concept?: string
}

export interface MusicTheoryStatus {
  level: string
  instrument: string
  session_count: number
  weak_concepts: string[]
  strong_concepts: string[]
  llm_available: boolean
  vision_available: boolean
}

export type WsMessage =
  | { type: 'status'; data: { state: CorvusState; message?: string } }
  | { type: 'analysis'; data: VisionAnalysis }
  | { type: 'activity'; data: ActivityEntry }
  | { type: 'response'; data: ConversationMessage & { audioB64?: string } }
  | { type: 'frame'; data: { image: string; annotations: Annotation[] } }
  | { type: 'neural_update'; data: { nodes: NeuralNode[] } }
  | { type: 'transcript'; data: { text: string; final: boolean } }
  | { type: 'gesture'; data: GestureEvent }
  | { type: 'alert'; data: AlertEvent }
  | { type: 'screen_context'; data: ScreenContext }
  | { type: 'memory_result'; data: { query: string; results: MemoryResult[] } }
  | { type: 'pointer_element'; data: PointerElement }
  | { type: 'code_change'; data: CodeChangeResult }
  | { type: 'workspace'; data: WorkspaceInfo }
  | { type: 'cloud_boost_request'; data: { reason: string } }
  | { type: 'cloud_boost_active'; data: { seconds_remaining: number; minutes: number } }
  | { type: 'cloud_boost_warning'; data: { seconds_remaining: number } }
  | { type: 'cloud_boost_expired'; data: Record<string, never> }
  | { type: 'posture_update'; data: PostureState }
  | { type: 'terminal_result'; data: TerminalResult }
  | { type: 'browser_action'; data: BrowserActionResult & { screenshot_b64?: string } }
  | { type: 'scan_result'; data: ScanResult }
  | { type: 'meeting_state'; data: MeetingStateData }
  | { type: 'style_update'; data: StyleUpdate }
  | { type: 'style_result'; data: StyleResult }
  | { type: 'cognitive_state'; data: CognitiveStateData }
  | { type: 'system_stats'; data: SystemStats }
  | { type: 'action_request'; data: ActionRequestData }
  | { type: 'action_result'; data: ActionResultData }
  | { type: 'action_cancelled'; data: Record<string, never> }
  | { type: 'action_timeout'; data: Record<string, never> }
  | { type: 'gesture_training_state'; data: GestureTrainingState }
  | { type: 'gesture_status'; data: GestureStatus }
  | { type: 'study_mode_enter'; data: { event: string; timestamp: string } }
  | { type: 'study_mode_exit'; data: { event: string; duration_minutes: number; timestamp: string } }
  | { type: 'study_packet'; data: StudyPacketData }
  | { type: 'study_status'; data: StudyStatusData }
  | { type: 'study_assist'; data: { text: string; timestamp: string } }
  | { type: 'study_scan_assist'; data: Record<string, unknown> }
  | { type: 'music_theory_result'; data: MusicTheoryResult }
  | { type: 'music_theory_check_result'; data: MusicTheoryCheckResult }
  | { type: 'music_theory_status'; data: MusicTheoryStatus }
  | { type: 'design_memory_stats'; data: Record<string, unknown> }
  | { type: 'design_intelligence_stats'; data: DesignIntelligenceStats }
  | { type: 'design_intelligence_result'; data: DesignIntelligenceResult }
  | { type: 'clipboard_event'; data: ClipboardEventData }
  | { type: 'video_note_ready'; data: VideoNoteData }
  | { type: 'workflow_state'; data: { recording: boolean; step_count: number } }
  | { type: 'workflow_list'; data: { workflows: WorkflowInfo[] } }
  | { type: 'workflow_result'; data: WorkflowResult }
  | { type: 'second_brain_result'; data: { results: SecondBrainSearchResult[]; synthesis: string; query: string } }
  | { type: 'second_brain_status'; data: SecondBrainStatus }
  | { type: 'productivity_summary'; data: ProductivitySummary }
  | { type: 'productivity_week'; data: { days: ProductivitySummary[]; avg_focus: number; total_commits: number } }
  | { type: 'color_identified'; data: { color: string; hex: string; description: string } }
  | { type: 'region_captured'; data: RegionCapture }
  | { type: 'cortex_thought'; data: CortexThought }
  | { type: 'cortex_stats'; data: CortexStats }
  | { type: 'hand_landmarks'; data: { hands: any[] } }
  | { type: 'hand_tracking_hud'; data: { enabled: boolean } }
  | { type: 'air_mouse_state'; data: Record<string, unknown> }
  | { type: 'air_mouse_action'; data: Record<string, unknown> }
  | { type: 'air_mouse_monitors_info'; data: { monitors: any[] } }
  | { type: 'air_mouse_sensitivity_applied'; data: Record<string, unknown> }
  | { type: 'ambient_genius_state'; data: { active: boolean; idle_sec?: number; tasks_done?: number } }
  | { type: 'ambient_genius_result'; data: { task: string; result: string; timestamp: string; tasks_done: number } }
  | { type: 'voice_mode'; data: { silenced: boolean } }
  | { type: 'intent_context'; data: { context: string; task?: string; last_cmd?: string; last_voice?: string } }
  | { type: 'cognitive_dashboard'; data: Record<string, unknown> }
  | { type: 'goal_list'; data: Record<string, unknown> }
  | { type: 'shadow_sessions'; data: Record<string, unknown> }
  | { type: 'procrastination_status'; data: Record<string, unknown> }
  | { type: 'intent_stack'; data: Record<string, unknown> }
  | { type: 'knowledge_status'; data: Record<string, unknown> }
  | { type: 'routine_status'; data: Record<string, unknown> }
  | { type: 'clipboard_status'; data: { available: boolean } }
  | { type: 'voice_fingerprint_status'; data: { enrolled: boolean; engine: string; threshold: number; last_score: number; last_reject: boolean } }
  | { type: 'voice_fingerprint_enrolled'; data: { ok: boolean; enrolled?: boolean; engine?: string; threshold?: number; error?: string } }
  | { type: 'watchdog_status'; data: { cpu: number; ram_mb: number; vision_interval: number; stale_subsystems: string[]; heartbeats: Record<string, number>; ts?: string } }
  | { type: 'watchdog_alert'; data: { level: string; msg: string } }
  | { type: 'watchdog_throttle'; data: { cpu: number; vision_interval: number } }
  | { type: 'camera_status'; data: { available: boolean } }
  | { type: 'partial_transcript'; data: { text: string } }
  | { type: 'perf_mode'; data: { mode: string } }

export interface DesignIntelligenceStats {
  node_count: number
  strong_likes: string[]
  strong_rejections: string[]
  explicit_rules: string[]
  explicit_rejections: string[]
  active_profile: string | null
  profiles: Array<{ name: string; description: string; custom: boolean; active: boolean }>
  vision_boards: number
  trends: Array<{ category: string; direction: string; delta: number }>
  last_updated: string
}

export interface DesignIntelligenceResult {
  source: string
  result?: string
  intent?: string
  parameters?: Record<string, unknown>
}

export interface ClipboardEventData {
  type: string
  content: string
  insight: string
  color?: string
  language?: string
  timestamp: string
}

export interface VideoNoteData {
  video_id: string
  title: string
  url: string
  key_points: string[]
  obsidian_path: string
  timestamp: string
}

export interface WorkflowInfo {
  name: string
  description: string
  step_count: number
  run_count: number
  tags: string[]
  last_run: string
}

export interface WorkflowResult {
  success: boolean
  steps_run: number
  errors: unknown[]
  workflow_name: string
}

export interface SecondBrainSearchResult {
  source: string
  content: string
  title: string
  score: number
  timestamp: string
  path: string
}

export interface SecondBrainStatus {
  vault_connected: boolean
  workspace_connected: boolean
  memory_connected: boolean
  terminal_entries: number
}

export interface ProductivitySummary {
  date: string
  focus_score: number
  coding_minutes: number
  study_minutes: number
  design_actions: number
  commands_run: number
  commits: number
  posture_score: number
  state_changes: number
  top_state: string
}

export interface CognitiveStateData {
  state: 'focused' | 'debugging' | 'researching' | 'fatigued' | 'meeting' | 'idle' | 'switching'
  suppression: 'none' | 'soft' | 'hard' | 'silent'
  response_style: 'brief' | 'normal' | 'detailed'
  interrupt_allowed: boolean
  preload_hints: string[]
  tool_chain: string[]
  why: string
  confidence: number
}

export interface CortexThought {
  query: string
  associations: string[]
  assemblies: string[]
  active_labels: string[]
  confidence: number
  seed_concepts: string[]
}

export interface CortexStats {
  neurons: number
  synapses: number
  assemblies: number
  step: number
  active_recently: number
  avg_weight: number
  top_neurons: Array<{ label: string; fires: number }>
  assembly_names: string[]
  cortex_steps: number
  last_associations: string[]
  last_assemblies: string[]
}

export interface RegionCapture {
  image: string
  analysis: string
  error?: boolean
  coords?: { x_pct: number; y_pct: number; w_pct: number; h_pct: number }
}

export interface SystemStats {
  cpu: number
  ram: number
  gpu: number
  gpu_mem: number      // percent
  gpu_mem_gb: number   // actual GB used
  gpu_temp: number
  gpu_name: string
  summary: string
  perf_mode?: string  // NORMAL | WARM | HOT | EMERGENCY
  llm_model?: string
}
