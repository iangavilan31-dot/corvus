// CORVUS spatial panels — holographic, readable surfaces that exist in the
// room with you. Spawned by voice (or a dev key), grabbed with a pinch,
// moved with your hand (weighted), released with inertia, and dismissed by
// throwing them away. No permanent chrome — they only exist when summoned.

import { useEffect, useReducer, useRef, useState } from 'react'
import { getHand, getHandB, getSkeleton } from './handTracker'
import { spatial } from './spatialState'
import { spawnSpatial, spawnSim, openMemoryAtHand, nudgeFocusedScale, dismissLastSpatial, dismissSpatialByType, dismissAllSpatial, setSpatialMode, getSpatialMode, getFocusedScale, setBrainSpotlight } from './SpatialObjects'
import type { SimKind } from './SpatialObjects'
import { captureFrame } from './handTracker'
import type { SpatialType, SpatialMode, CategoryKey } from './SpatialObjects'

// Minimal Web Speech API typing (not in this project's TS lib).
interface SRResult { 0: { transcript: string; confidence: number }; isFinal: boolean }
interface SREvent { resultIndex: number; results: { length: number } & Record<number, SRResult> }
interface SRecognition {
  continuous: boolean; interimResults: boolean; lang: string
  onresult: ((e: SREvent) => void) | null
  onerror: (() => void) | null
  onend: (() => void) | null
  start(): void; stop(): void
}

type PanelType = 'youtube' | 'notes' | 'memory' | 'code' | 'web'

interface Panel {
  id: number
  type: PanelType
  title: string
  query?: string
  url?: string                  // for 'web' panels
  x: number; y: number          // centre, px
  w: number; h: number
  scale: number                 // two-hand resize multiplier
  vx: number; vy: number
  born: number
  grabbed: boolean
  offX: number; offY: number    // grab offset
  reading?: 'loading' | 'done' | 'fail'
  readText?: string
  frozen?: boolean              // locked = pinned: hands can't move/resize it
  dying: boolean
  dyingSince?: number
}

let uid = 1

const TITLES: Record<PanelType, string> = {
  youtube: 'YouTube',
  notes: 'Notes',
  memory: 'Memory',
  code: 'Workspace',
  web: 'Web',
}

function spawn(
  type: PanelType, query: string | undefined, hx: number, hy: number, url?: string,
): Panel {
  const w = type === 'youtube' ? 520 : type === 'web' ? 560 : type === 'memory' ? 360 : 340
  const h = type === 'youtube' ? 360 : type === 'web' ? 420 : type === 'memory' ? 300 : 280
  // place where the hand is pointing if present, else a calm off-centre spot
  const x = hx > 0 ? hx : window.innerWidth * 0.34
  const y = hy > 0 ? hy : window.innerHeight * 0.46
  return {
    id: uid++, type, title: TITLES[type], query, url,
    x, y, w, h, scale: 1, vx: 0, vy: 0, born: performance.now(),
    grabbed: false, offX: 0, offY: 0, dying: false,
  }
}

type IntentKind = 'create' | 'resize' | 'move' | 'dismiss' | 'unsummon' | 'read' | 'lock' | 'unlock' | 'refine' | 'reopen' | 'open' | 'system' | 'control' | 'summarize' | 'browse' | 'agent' | 'spawn3d' | 'mode' | 'homework' | 'none'
interface Intent {
  kind: IntentKind
  type?: PanelType; q?: string; url?: string
  all?: boolean; scaleMul?: number; action?: string; seek?: number
  instruction?: string; summarize?: boolean; goal?: string
  target?: string                // for unsummon: brain|globe|cube|sphere|torus|all
  wake?: boolean
}

// Live YouTube panels — iframe element + resolved video id, so voice can
// operate the actual player ("pause it") via the IFrame postMessage API.
const ytFrames = new Map<number, HTMLIFrameElement>()
const ytVideoIds = new Map<number, string>()
function ytCmd(id: number, func: string, args: unknown[] = []) {
  const f = ytFrames.get(id)
  f?.contentWindow?.postMessage(
    JSON.stringify({ event: 'command', func, args }), '*')
}

// ── WAKE NAME ── one source of truth. "Nova" is STT-robust (common word,
// two clear syllables) — change this single line to rename the assistant.
// We also accept the most common mis-hearings so it never fails to wake.
const WAKE_NAME = 'Nova'
const WAKE_RE = /\b(nova|no va|novah)\b/

// Clean a spoken search query so a run-on sentence doesn't become the query.
// "search for lo-fi and then okay i told nova..." → "lo-fi". Cuts at the verb,
// stops at the first boundary word/punctuation, caps to a few words.
function cleanQuery(s: string): string {
  let q = (s || '').toLowerCase().trim()
  // take whatever comes AFTER the last search verb, if present
  const verb = q.match(/\b(?:search(?: for)?|google|look up|find|play|put on|watch|for)\s+(.+)$/)
  if (verb) q = verb[1]
  // stop at the first boundary that signals the command is over
  q = q.split(/\b(?:and|then|okay|ok|so|also|but|nova|please|on youtube|in the|i just|i wanted|i told|you know|that it|just didn'?t|didn'?t)\b/)[0]
  q = q.replace(/[.,!?;].*$/, '')            // cut at punctuation
  q = q.replace(/\byoutube\b/g, '').replace(/\s+/g, ' ').trim()
  const words = q.split(' ').filter(Boolean)
  if (words.length > 6) q = words.slice(0, 6).join(' ')   // cap length
  return q
}

// Words that are CONTROL or chrome — never part of a real search query.
const STRIP = /\b(open|show|me|play|pull|bring|up|a|an|the|new|tab|window|please|nova|corvus|can|you|could|would|go|to|now|here|right here|over here|over|there|this|that|it|on|my|screen|in|space|for|of|and|then|put|place|move|make|set|i|want|need|let'?s|just|gimme|give)\b/g

// Natural-language → spatial intent. Understands the DIFFERENCE between
// controlling an existing panel ("make it way smaller", "move it here") and
// creating something ("open google", "search X"). Only real subjects get
// searched — never filler like "right here" or "way smaller".
function buildIntent(text: string): Intent | null {
  let s = text.toLowerCase().trim()
  if (!s) return null

  // ── COMMAND GATE ── Only act on speech clearly addressed to NOVA.
  // Either it contains the wake word, or it STARTS (after a little filler)
  // with an explicit imperative. Everything else — ordinary talking,
  // "okay pause", "another no no" — is ignored. No more accidental tabs.
  const wake = WAKE_RE.test(s)
  if (wake) s = s.replace(new RegExp('^.*?' + WAKE_RE.source + '[\\s,]*'), '').trim()
  s = s.replace(/^(?:hey|ok|okay|yo|so|well|um+|uh+|please|can you|could you|would you|i (?:want|need)(?: to| you to)?|let'?s|just|go ahead(?: and)?)\s+/g, '').trim()
  const CMD = /^(open|search|google|show(?: me)?|play|pull up|bring up|watch|look up|find|make (?:it|this|that)|resize|grow|shrink|zoom|move (?:it|this|that)|put (?:it|this|that)|bring (?:it|this|that)|drag|dismiss|close|clear|delete|get rid|read|summari[sz]e|take (?:a )?note|notes?|new note|remember|recall|memory|code|workspace|lock|unlock|hold|this|that)\b/
  if (!CMD.test(s) && !wake) return null
  if (!s) return null

  // lock / unlock the working panel
  if (/^(unlock|release)\b|\bunlock\b/.test(s)) return { kind: 'unlock' }
  if (/^lock\b|\block (it|this|that|on|in)\b|^hold (it|this|that)\b/.test(s))
    return { kind: 'lock' }

  // 1. dismiss
  if (/^(dismiss|close|clear|delete|get rid)\b/.test(s) || /\b(go away)\b/.test(s))
    return { kind: 'dismiss', all: /\b(all|everything)\b/.test(s) }

  // 1b. read / summarise the focused tab
  if (/^(read|summari[sz]e)\b/.test(s) || /\bread (it|this|that|the (tab|page|video|article|site))\b/.test(s))
    return { kind: 'read' }

  // 1c. REFINE the focused tab — re-search / redirect it in place instead
  // of opening a new one. Triggered when the command references the
  // existing surface ("this/that/it/the tab/the search/the box").
  const refersExisting = /\b(this|that|it|the (tab|search|box|page|video|results?))\b/.test(s)
  const wantsSearch = /\b(search|look up|google|find|change|set|make)\b/.test(s)
  if (refersExisting && wantsSearch) {
    const onYT = /\b(on|in|to|using|with)\s+youtube\b/.test(s) || /\byoutube\b/.test(s)
    const rm = s.match(/(?:search(?: this)?(?: for)?|look up|find|google|change (?:it|this) to|set (?:it|this) to|make (?:it|this))\s+(.+?)(?:\s+(?:on|in|to|using|with)\s+(?:youtube|google).*)?$/)
    let rq = rm ? rm[1] : ''
    rq = rq.replace(/\b(this|that|it|the (tab|search|box|page|video|results?)|please|now|for me|right here|over here|here|there)\b/g, '')
      .replace(/\s+/g, ' ').trim()
    return { kind: 'refine', type: onYT ? 'youtube' : 'web', q: rq || undefined }
  }

  // 2. resize (control — NOT a search). Magnitude from "way/much/a lot".
  const big = /\b(bigger|larger|grow|enlarge|expand|zoom in|scale up|huge|massive)\b/.test(s)
  const small = /\b(smaller|tinier|tiny|shrink|reduce|zoom out|scale down|way small)\b/.test(s)
  if ((big || small) && !/\b(search|google|youtube|open .*\.(com|org|net))\b/.test(s)) {
    const strong = /\b(way|much|a lot|lot|really|super|tiny|huge|massive)\b/.test(s)
    return { kind: 'resize', scaleMul: big ? (strong ? 1.9 : 1.35) : (strong ? 0.5 : 0.72) }
  }

  // 3. move "(move/put/bring) it (over) here/there"
  if (/\b(move|put|place|bring|drag)\b.*\b(here|there)\b/.test(s) &&
      !/\b(search|open|google|youtube)\b/.test(s))
    return { kind: 'move' }

  // 4. create — detect an explicit DOMAIN first ("open youtube.com",
  // "go to github.com"). Saying a site = open that site, never a search.
  const dm = s.match(/\b([a-z0-9-]{2,}\.(?:com|org|net|io|ai|dev|co|gov|edu|tv))\b(\/\S*)?/)
  let type: PanelType | null = null
  let domainHost: string | null = null
  if (dm) {
    domainHost = dm[1] + (dm[2] || '')
    type = /youtube\./.test(dm[1] + '.') ? 'youtube' : 'web'
  } else if (/youtube|video|\bvids?\b/.test(s)) type = 'youtube'
  else if (/\bnotes?\b/.test(s)) type = 'notes'
  else if (/\bmemor|remember|recall\b/.test(s)) type = 'memory'
  else if (/\bcode\b|workspace|program/.test(s)) type = 'code'
  else if (/google|search|look up|find|browser|website|\bsite\b|open|tab|pull up|show me|go to/.test(s)) type = 'web'
  if (!type) return null

  // A query is ONLY taken from an explicit search verb. Then it's cleaned
  // and SANITY-CHECKED — if nothing meaningful survives (just filler /
  // "in a tab" / a bare domain) we open the surface with NO search rather
  // than searching junk.
  const verb = s.match(/(?:search(?: for)?|look(?:ing)? up|google|find(?: me)?|about|watch|play)\s+(.+?)(?:\s+(?:right here|over here|here|there|for me|now|please|in (?:a|the) (?:new )?tab|on youtube|on google)\b.*)?$/)
  const cleanQuery = (raw: string): string | undefined => {
    const t = raw
      .replace(/\b[a-z0-9-]{2,}\.(?:com|org|net|io|ai|dev|co|gov|edu|tv)\b\S*/g, ' ')
      .replace(STRIP, ' ')
      .replace(/\b(youtube|video|videos|vids?|google|website|site|tab|window|page|dot ?com|browser|in|on)\b/g, ' ')
      .replace(/[^\w\s]/g, ' ')
      .replace(/\s+/g, ' ')
      .trim()
    const toks = t.split(' ').filter(x => x.length > 1)
    return toks.length ? toks.join(' ') : undefined
  }
  const query = verb ? cleanQuery(verb[1]) : undefined

  let url: string | undefined
  if (type === 'web') {
    if (domainHost) url = domainHost.startsWith('http') ? domainHost : 'https://' + domainHost
    else if (query) url = `https://www.google.com/search?igu=1&q=${encodeURIComponent(query)}`
    else url = 'https://www.google.com/webhp?igu=1'   // bare "open google"
  }
  return { kind: 'create', type, q: query, url }
}

// Read the focused panel aloud + show its text. Pulls a clean text version
// of the page through r.jina.ai (CORS reader), speaks it, displays it.
async function readPanel(p: Panel, force: () => void) {
  let src = ''
  if (p.type === 'web' && p.url) src = p.url.replace(/[?&]igu=1/, '').replace('/webhp', '/search')
  else if (p.type === 'youtube') src = `https://www.youtube.com/results?search_query=${encodeURIComponent(p.query || '')}`
  else { p.reading = 'done'; p.readText = p.type === 'notes' ? 'Your notes are empty.' : 'Nothing to read here.'; force(); return }

  p.reading = 'loading'; p.readText = undefined; force()
  const proxies = [
    `https://r.jina.ai/${src}`,
    `https://corsproxy.io/?url=${encodeURIComponent(src)}`,
  ]
  for (const u of proxies) {
    try {
      const txt = await fetch(u).then(r => r.text())
      const clean = txt.replace(/\s+/g, ' ').trim()
      if (clean.length > 120) {
        p.reading = 'done'
        p.readText = clean.slice(0, 6000)
        force()
        try {
          window.speechSynthesis.cancel()
          const ut = new SpeechSynthesisUtterance(clean.slice(0, 1400))
          ut.rate = 1.02; ut.pitch = 1
          window.speechSynthesis.speak(ut)
        } catch { /* speech optional */ }
        return
      }
    } catch { /* next proxy */ }
  }
  p.reading = 'fail'; force()
}

export default function SpatialPanels() {
  const panels = useRef<Panel[]>([])
  const nodes = useRef<Map<number, HTMLDivElement>>(new Map())
  const [, force] = useReducer(x => x + 1, 0)
  const [status, setStatus] = useState('')
  const statusT = useRef<number | undefined>(undefined)
  // CORVUS is SILENT by default — visual ack only. It only speaks back when
  // the user explicitly starts a conversation ("corvus let's talk").
  const conversing = useRef(false)
  const notify = (text: string, speak?: string | false) => {
    setStatus(text)
    window.clearTimeout(statusT.current)
    statusT.current = window.setTimeout(() => setStatus(''), 1600)
    // No spoken confirmations unless we're explicitly in a conversation.
    if (speak !== false && conversing.current) {
      try {
        window.speechSynthesis.cancel()
        const u = new SpeechSynthesisUtterance(speak || text)
        u.rate = 1.18; u.pitch = 1; u.volume = 0.9
        window.speechSynthesis.speak(u)
      } catch { /* speech optional */ }
    }
  }
  const held = useRef<number | null>(null)
  const locked = useRef<number | null>(null)   // voice-locked focus panel
  const hoverId = useRef<number | null>(null)   // panel the hand is over
  const lastClosed = useRef<{ type: PanelType; query?: string; url?: string } | null>(null)
  const pendingBrowse = useRef<{ url?: string; instruction?: string; summarize?: boolean } | null>(null)
  const pendingAgent = useRef<string | null>(null)
  const autoMode = useRef(true)   // autonomous by default — no per-step asking
  const lastSuggested = useRef<{ preview: string; steps: unknown[] } | null>(null)
  const last = useRef({ hx: 0, hy: 0, t: 0, pinch: 0 })
  const resize = useRef<{ id: number | null; baseSpan: number; baseScale: number; since: number }>({
    id: null, baseSpan: 0, baseScale: 1, since: 0,
  })

  // ── Voice intents ────────────────────────────────────────────────────────
  useEffect(() => {
    const w = window as unknown as {
      webkitSpeechRecognition?: new () => SRecognition
      SpeechRecognition?: new () => SRecognition
    }
    const SR = w.webkitSpeechRecognition || w.SpeechRecognition
    if (!SR) { console.warn('[CORVUS] SpeechRecognition unsupported — use keys 1/2/3, 0 to dismiss'); return }
    const rec = new SR()
    rec.continuous = true
    rec.interimResults = true   // live subtitles update word-by-word
    rec.lang = 'en-US'

    const find = (id: number | null) =>
      id != null ? panels.current.find(p => p.id === id && !p.dying) || null : null
    // Focus priority: voice-locked → physically held → resizing →
    // hand-hovered → most-recent. This is what every control command acts on.
    const targetPanel = () =>
      find(locked.current) || find(held.current) || find(resize.current.id)
      || find(hoverId.current)
      || [...panels.current].reverse().find(p => !p.dying) || null

    const closePanel = (p: Panel) => {
      lastClosed.current = { type: p.type, query: p.query, url: p.url }
      p.dying = true
      if (locked.current === p.id) locked.current = null
    }

    const runBrowse = (payload: { url?: string; instruction?: string; summarize?: boolean }, confirm = false) => {
      notify(payload.url ? 'OPENING…' : payload.summarize ? 'READING…' : 'WORKING…',
        payload.url ? 'on it' : 'working on it')
      fetch('/api/browse', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ ...payload, confirm }),
      }).then(r => r.json()).then(j => {
        if (j.needsConfirm) {
          pendingBrowse.current = payload
          notify('CONFIRM? say “yes do it”', j.summary || 'confirm?')
          return
        }
        pendingBrowse.current = null
        if (j.summary) {
          const np = spawn('notes', undefined,
            window.innerWidth * 0.68, window.innerHeight * 0.42)
          np.title = 'Notes · page'; np.reading = 'done'; np.readText = j.summary
          panels.current.push(np); force()
          try {
            window.speechSynthesis.cancel()
            const u = new SpeechSynthesisUtterance(j.summary.slice(0, 700))
            u.rate = 1.05; window.speechSynthesis.speak(u)
          } catch { /* optional */ }
        } else {
          notify(j.ok ? 'DONE' : `couldn’t: ${j.error || 'failed'}`, j.ok ? 'done' : 'that did not work')
        }
      }).catch(() => notify('browser unavailable', 'browser unavailable'))
    }

    const runAgent = (goal: string, confirm = false) => {
      notify('WORKING…', autoMode.current ? 'on it' : 'working')
      fetch('/api/agent', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ goal, auto: autoMode.current, confirm }),
      }).then(r => r.json()).then(j => {
        if (j.needsConfirm) {
          pendingAgent.current = goal
          notify('CONFIRM? say “yes do it”', j.summary || 'confirm?')
          return
        }
        pendingAgent.current = null
        const last = Array.isArray(j.log) && j.log.length ? j.log[j.log.length - 1] : (j.ok ? 'done' : 'failed')
        notify(`DONE · ${String(last).slice(0, 40)}`, 'done')
      }).catch(() => notify('agent unavailable', 'agent unavailable'))
    }

    // Runs a resolved intent. Same code path whether the intent came from
    // the local LLM (reasoning) or the regex fallback (offline).
    const execute = (i: Intent) => {
      const h = getHand()
      const pointing = h.present > 0.4
      const hx = pointing ? (h.ix * 0.5 + 0.5) * window.innerWidth : 0
      const hy = pointing ? (0.5 - h.iy * 0.5) * window.innerHeight : 0

      if (i.kind === 'none') return
      if (i.kind === 'spawn3d') {
        const t = (i.type as SpatialType) || 'brain'
        spawnSpatial(t)
        notify(`SUMMONED · ${t.toUpperCase()}`, `spawning ${t}`)
        return
      }
      if (i.kind === 'mode') {
        const m = (i.action as SpatialMode) || 'free'
        setSpatialMode(m)
        notify(m === 'free' ? 'RELEASED' : `MODE · ${m.toUpperCase()}`,
          m === 'free' ? 'released' : m)
        return
      }
      if (i.kind === 'homework') {
        // Assistive flow: pull up Classroom, list every assignment with due
        // dates, open the most urgent one, summarise what it asks. (I draft
        // and brief — you stay the author on what gets submitted.)
        runAgent('Go to https://classroom.google.com . For each class, list every assignment due in the next 7 days with its due date. Then open the most urgent assignment and summarise what it asks the user to do.')
        notify('HOMEWORK · pulling up Classroom', 'pulling up your homework')
        return
      }
      if (i.kind === 'agent' && i.goal) { runAgent(i.goal); return }
      if (i.kind === 'browse') {
        runBrowse({ url: i.url, instruction: i.instruction, summarize: i.summarize })
        return
      }
      if (i.kind === 'open' && i.url) {
        const host = i.url.replace(/^https?:\/\/(www\.)?/, '').split('/')[0]
        notify(`OPENING · ${host}`, `opening ${host.split('.')[0]}`)
        fetch('/api/system', {
          method: 'POST', headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ action: 'open_url', url: i.url }),
        }).catch(() => notify('open failed', false))
        return
      }
      if (i.kind === 'system') {
        if (i.action === 'screenshot') {
          notify('SCREENSHOT', 'screenshot taken')
          fetch('/api/system', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'screenshot' }),
          }).then(r => r.json()).then(j => {
            if (j?.saved) notify('SAVED → Pictures/CORVUS', false)
          }).catch(() => notify('screenshot failed', false))
        }
        return
      }
      if (i.kind === 'lock') {
        const p = targetPanel()
        if (p) {
          // FREEZE: pin it in place, kill motion, release any hand holding it
          p.frozen = true; p.vx = 0; p.vy = 0; p.grabbed = false
          if (held.current === p.id) held.current = null
          locked.current = p.id
          notify('LOCKED · FROZEN', 'locked')
        } else notify('nothing to lock', 'nothing to lock')
        force(); return
      }
      if (i.kind === 'unlock') {
        const p = find(locked.current) || targetPanel()
        if (p) p.frozen = false
        locked.current = null
        notify('UNLOCKED', 'unlocked'); force(); return
      }
      if (i.kind === 'reopen') {
        const lc = lastClosed.current
        if (!lc) { notify('nothing to reopen', 'nothing to reopen'); return }
        panels.current.push(spawn(lc.type, lc.query, hx, hy, lc.url))
        notify(`REOPENED · ${lc.type}`, 'reopened')
        force(); return
      }
      if (i.kind === 'dismiss') {
        if (i.all) {
          panels.current.forEach(p => { if (!p.dying) closePanel(p) })
          dismissAllSpatial()
          notify('CLEARED', 'cleared')
        }
        else { const p = targetPanel(); if (p) { closePanel(p); notify('CLOSED', 'closed') } else notify('nothing to close', false) }
        force(); return
      }
      if (i.kind === 'unsummon') {
        const t = (i.target || '').toLowerCase()
        if (!t || t === 'all') {
          dismissAllSpatial(); notify('DISMISSED · ALL', 'cleared the room'); return
        }
        const map: Record<string, SpatialType> = {
          brain: 'brain', mind: 'brain',
          globe: 'globe', earth: 'globe', world: 'globe', planet: 'globe',
          cube: 'cube', box: 'cube',
          sphere: 'sphere', ball: 'sphere',
          torus: 'torus', donut: 'torus', ring: 'torus',
        }
        const st = map[t]
        if (st) {
          const ok = dismissSpatialByType(st)
          notify(ok ? `DISMISSED · ${st.toUpperCase()}` : `no ${st} to close`,
                 ok ? `closed the ${st}` : false)
        } else {
          dismissLastSpatial(); notify('DISMISSED', 'closed')
        }
        return
      }
      if (i.kind === 'resize') {
        const p = targetPanel()
        if (p) { p.scale = Math.max(0.4, Math.min(3.6, p.scale * (i.scaleMul || 1))); notify('RESIZED', false) }
        else notify('nothing to resize', false)
        return
      }
      if (i.kind === 'move') {
        const p = targetPanel()
        if (p && pointing) { p.x = hx; p.y = hy; p.vx = p.vy = 0; notify('MOVED', false) }
        return
      }
      if (i.kind === 'control') {
        const p = targetPanel()
        if (!p || p.type !== 'youtube') { notify('no video focused', false); return }
        const a = (i.action || '').toLowerCase()
        if (a === 'pause') { ytCmd(p.id, 'pauseVideo'); notify('PAUSED', false) }
        else if (a === 'play') { ytCmd(p.id, 'playVideo'); notify('PLAYING', false) }
        else if (a === 'mute') { ytCmd(p.id, 'mute'); notify('MUTED', false) }
        else if (a === 'unmute') { ytCmd(p.id, 'unMute'); notify('UNMUTED', false) }
        else if (a === 'restart') { ytCmd(p.id, 'seekTo', [0, true]); ytCmd(p.id, 'playVideo'); notify('RESTARTED', false) }
        else notify('can’t do that to the video', false)
        return
      }
      if (i.kind === 'summarize') {
        const p = targetPanel()
        if (!p) { notify('nothing focused', 'nothing focused'); return }
        if (p.type === 'youtube') {
          const vid = ytVideoIds.get(p.id)
          if (!vid) { notify('video still loading', 'one moment'); return }
          notify('TAKING NOTES…', 'taking notes')
          const np = spawn('notes', p.query, hx || window.innerWidth * 0.7, hy || window.innerHeight * 0.4)
          np.reading = 'loading'
          panels.current.push(np); force()
          fetch(`/api/yt_notes?vid=${encodeURIComponent(vid)}`)
            .then(r => r.json())
            .then(j => {
              np.title = `Notes · ${j.title || p.query || 'video'}`
              np.reading = 'done'
              np.readText = j.summary || 'No summary available.'
              force()
              try {
                window.speechSynthesis.cancel()
                const u = new SpeechSynthesisUtterance((j.summary || '').slice(0, 700))
                u.rate = 1.05; window.speechSynthesis.speak(u)
              } catch { /* speech optional */ }
            })
            .catch(() => { np.reading = 'fail'; force() })
        } else {
          notify('READING…', false); readPanel(p, force)
        }
        return
      }
      if (i.kind === 'read') {
        const p = targetPanel()
        if (p) { notify('READING…', false); readPanel(p, force) }
        else notify('nothing to read', 'nothing to read')
        return
      }
      if (i.kind === 'refine') {
        const p = targetPanel()
        if (!p) { notify('no tab focused', 'no tab focused'); return }
        const q = i.q || p.query
        if (i.type === 'youtube') {
          p.type = 'youtube'; p.query = q; p.url = undefined; p.title = TITLES.youtube
        } else {
          p.type = 'web'; p.query = q
          p.url = q
            ? `https://www.google.com/search?igu=1&q=${encodeURIComponent(q)}`
            : 'https://www.google.com/webhp?igu=1'
          p.title = TITLES.web
        }
        p.reading = undefined; p.readText = undefined
        notify(`UPDATED${q ? ' · ' + q : ''}`, 'updated')
        force(); return
      }
      if (i.kind === 'create' && i.type) {
        let url = i.url
        if (i.type === 'web') {
          const isGoogle = !url || /google\.[a-z.]+\/(search|webhp)/.test(url)
          if (isGoogle) {
            url = i.q
              ? `https://www.google.com/search?igu=1&q=${encodeURIComponent(i.q)}`
              : 'https://www.google.com/webhp?igu=1'
          } else if (url && !/^https?:\/\//.test(url)) {
            url = 'https://' + url
          }
        }
        panels.current.push(spawn(i.type, i.q, hx, hy, url))
        notify(`${i.type.toUpperCase()}${i.q ? ' · ' + i.q : ''}`, `opening ${i.type}`)
        force()
      }
    }

    // ── WORKFLOW LEARNING ── log each meaningful action; the backend detects
    // repeated sequences and returns a suggestion when it's HIGH-confidence.
    const trackAction = (key: string, label: string, payload?: Record<string, unknown>) => {
      fetch('/api/workflow/log', {
        method: 'POST', headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ key, label, payload: payload || {} }),
      }).then(r => r.json()).then(j => {
        if (j && j.suggestion && j.suggestion.preview) {
          // Non-annoying: a quiet one-time prompt. Saving is opt-in by voice.
          lastSuggested.current = j.suggestion
          notify(`REPEATABLE · say "save workflow as …"`, `this looks repeatable — ${j.suggestion.preview}`)
        }
      }).catch(() => {})
    }

    // Replay a single stored step (mirror of the fast-path action map).
    const runStep = (step: { key: string; payload?: Record<string, unknown> }) => {
      const [kind, arg] = step.key.split(':')
      const h = getHand()
      const px = h.present > 0.4 ? (h.ix * 0.5 + 0.5) * window.innerWidth : 0
      const py = h.present > 0.4 ? (0.5 - h.iy * 0.5) * window.innerHeight : 0
      if (kind === 'panel') { panels.current.push(spawn(arg as PanelType, (step.payload?.q as string) || undefined, px, py)); force() }
      else if (kind === 'spawn') { spawnSpatial(arg as Parameters<typeof spawnSpatial>[0]) }
      else if (kind === 'sim') { spawnSim(arg as SimKind) }
      else if (kind === 'search') {
        const q = (step.payload?.q as string) || ''
        panels.current.push(spawn('web', q, px, py, `https://www.google.com/search?igu=1&q=${encodeURIComponent(q)}`)); force()
      } else if (kind === 'app') {
        const url = step.payload?.url as string
        if (url) fetch('/api/system', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ action: 'open_url', url }) }).catch(()=>{})
      }
    }

    const runWorkflow = (name: string) => {
      fetch(`/api/workflow/run/${encodeURIComponent(name)}`).then(r => r.json()).then(j => {
        if (!j || !j.ok) { notify(`no workflow "${name}"`, `i don't have a workflow called ${name}`); return }
        notify(`RUNNING · ${j.name}`, `running ${j.name}`)
        ;(j.steps as Array<{ key: string; payload?: Record<string, unknown> }>).forEach((s, idx) => {
          window.setTimeout(() => runStep(s), idx * 420)   // staggered so it reads as a sequence
        })
      }).catch(() => notify('workflow unavailable', false))
    }

    // CORVUS reasons about the request with the LOCAL LLM, given the live
    // screen state. Regex is only a fallback when the backend is offline.
    const act = async (text: string, conf: number) => {
      const raw = text.toLowerCase()
      const hasWake = WAKE_RE.test(raw)
      // ── WORKFLOW voice control ── save the detected sequence / run a saved one.
      {
        const saveM = raw.match(/\bsave (?:this |that |the )?workflow(?: as| called)?\s+(.+)$/)
        if (saveM) {
          const name = saveM[1].replace(/[."']/g, '').trim()
          fetch('/api/workflow/save', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ name }),
          }).then(r => r.json()).then(j => {
            notify(j.ok ? `SAVED · ${name}` : 'nothing to save', j.ok ? `saved workflow ${name}` : 'no recent sequence')
          }).catch(() => notify('save failed', false))
          return
        }
        const runM = raw.match(/\brun (?:my |the )?(?:workflow\s+)?(.+?)(?:\s+workflow)?$/)
        if (runM && /\brun\b/.test(raw) && !/\b(autonomous|agent|browser|homework)\b/.test(raw)) {
          // only treat as workflow-run if it isn't one of the other "run" fast-paths
          const name = runM[1].replace(/[."']/g, '').trim()
          if (name && name.length <= 40) { runWorkflow(name); return }
        }
      }
      if (/\b(fullscreen|full screen|immersive(?: mode)?|go fullscreen)\b/.test(raw)) {
        window.dispatchEvent(new CustomEvent('corvus_fullscreen'))
        notify('FULLSCREEN', false); return
      }
      // ── EXPLAIN REALITY ── point the webcam at anything → CORVUS understands.
      // "what am I looking at", "explain this", "read this", "take notes on this",
      // "explain this math", "summarize this whiteboard", "organize this".
      {
        let exMode: string | null = null
        if (/\b(read (this|it|that)|transcribe (this|it|that)|what does (this|it) say)\b/.test(raw)) exMode = 'read'
        else if (/\b(take notes|make notes|notes on (this|it)|turn (this|it) into notes)\b/.test(raw)) exMode = 'notes'
        else if (/\b(explain (this )?math|solve (this|it)|what'?s the answer|this equation|this problem)\b/.test(raw)) exMode = 'math'
        else if (/\b(summari[sz]e (this|it|that|the whiteboard|the board))\b/.test(raw)) exMode = 'summarize'
        else if (/\b(organi[sz]e (this|it|these notes))\b/.test(raw)) exMode = 'organize'
        else if (/\b(what (am i|are we) looking at|what is this|explain (this|it|that)|what'?s (this|happening here)|what am i seeing)\b/.test(raw)) exMode = 'explain'
        if (exMode) {
          const frame = captureFrame()
          if (!frame) {
            window.dispatchEvent(new CustomEvent('corvus_explain', { detail: { status: 'fail', text: "I can't see anything — is the camera on?" } }))
            return
          }
          // Ambient SPATIAL readout — NOT a panel. NOVA narrates what it sees.
          window.dispatchEvent(new CustomEvent('corvus_explain', { detail: { status: 'loading' } }))
          fetch('/api/explain', {
            method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ frame, mode: exMode, question: text }),
          }).then(r => r.json()).then(j => {
            if (j && j.ok && (j.text || '').trim()) {
              window.dispatchEvent(new CustomEvent('corvus_explain', {
                detail: { status: 'done', title: j.title || '', text: j.text },
              }))
              // NOVA speaks it — spatial, alive, not a silent box.
              try {
                window.speechSynthesis.cancel()
                const u = new SpeechSynthesisUtterance((j.text || '').slice(0, 600))
                u.rate = 1.04; window.speechSynthesis.speak(u)
              } catch { /* speech optional */ }
              // VISUALIZE (observe→understand→explain→VISUALIZE): if the
              // explanation is about a concept we can simulate, manifest the
              // matching sim alongside the narration. One, intentional, never clutter.
              const ex = ((j.title || '') + ' ' + (j.text || '')).toLowerCase()
              let viz: SimKind | null = null
              if (/\b(projectile|parabola|gravity|falling|thrown|trajectory)\b/.test(ex)) viz = 'projectile'
              else if (/\b(orbit|planet|gravitational pull|revolv)\b/.test(ex)) viz = 'orbit'
              else if (/\b(dna|double helix|nucleotide|base pair|genetic)\b/.test(ex)) viz = 'dna'
              else if (/\b(sine|cosine|wave|oscillat|frequency|waveform)\b/.test(ex)) viz = 'wave'
              else if (/\b(vector|force field|flow field)\b/.test(ex)) viz = 'vectors'
              else if (/\b(compound|exponential growth|market|inflation)\b/.test(ex)) viz = 'market'
              else if (/\b(function|graph|equation|y *= )\b/.test(ex)) viz = 'graph'
              if (viz) { spawnSim(viz); notify('VISUALIZING', false) }
            } else {
              window.dispatchEvent(new CustomEvent('corvus_explain', { detail: { status: 'fail', text: "I couldn't make that out — hold it steadier in frame." } }))
            }
          }).catch(() => window.dispatchEvent(new CustomEvent('corvus_explain', { detail: { status: 'fail', text: 'Vision is offline right now.' } })))
          return
        }
      }
      // Conversation toggle — only when ON does CORVUS speak back.
      if ((WAKE_RE.test(raw) && /\b(let'?s talk|chat with me|talk to me|conversation|have a conversation|let'?s have a conversation)\b/.test(raw)) ||
          /^(let'?s talk|conversation mode|talk back to me)\b/.test(raw)) {
        conversing.current = true; notify('CONVERSATION · on', 'i\'m listening'); return
      }
      if (/^(stop talking|be quiet|shut up|silence|end conversation|quiet mode|don'?t talk|stop chatting)\b/.test(raw)) {
        conversing.current = false
        try { window.speechSynthesis.cancel() } catch { /* */ }
        notify('SILENT', false); return
      }
      // Ambient observer — query the day's timeline / pause / resume.
      if (/\b(what (?:did i|have i) (?:do(?:ne)? )?(?:today|so far)|show (?:me )?(?:my )?(?:log|timeline|day|diary)|my (?:log|timeline|day|diary)|summari[sz]e (?:my )?(?:today|day)|what was i doing( earlier)?)\b/.test(raw)) {
        notify('PULLING TIMELINE…', false)
        fetch('/api/timeline?day=today').then(r => r.json()).then(j => {
          const h = getHand()
          const px = h.present > 0.4 ? (h.ix * 0.5 + 0.5) * window.innerWidth : 0
          const py = h.present > 0.4 ? (0.5 - h.iy * 0.5) * window.innerHeight : 0
          const np = spawn('notes', undefined, px, py)
          np.title = `Today · ${j.date}`
          np.reading = 'done'
          if (!j.entries || j.entries.length === 0) {
            np.readText = 'Nothing logged yet today. CORVUS is watching.'
          } else {
            np.readText = (j.entries as Array<{time:string;category:string;text:string}>)
              .map(e => `${e.time}  ${e.text}`).join('\n\n')
          }
          panels.current.push(np); force()
          notify(`TIMELINE · ${j.entries?.length || 0} entries`, false)
        }).catch(() => notify('timeline unavailable', false))
        return
      }
      if (/\b(pause (?:the )?(?:observer|observation|watching)|stop (?:watching|observing)|don'?t watch (?:me )?(?:any ?more)?)\b/.test(raw)) {
        fetch('/api/observer/pause', { method: 'POST' }).catch(()=>{})
        notify('OBSERVER · paused', false); return
      }
      if (/\b(resume (?:the )?(?:observer|observation|watching)|start (?:watching|observing)|watch me again|keep watching)\b/.test(raw)) {
        fetch('/api/observer/resume', { method: 'POST' }).catch(()=>{})
        notify('OBSERVER · watching', false); return
      }
      // ── SIMULATION MODE ── "simulate / visualize / show / model / graph …"
      {
        let sim: SimKind | null = null
        let simLabel: string | undefined
        if (/\b(projectile|throw a ball|cannon|trajectory)\b/.test(raw)) { sim = 'projectile'; simLabel = 'PROJECTILE MOTION' }
        else if (/\b(orbit|planet|solar system|gravity well|orbital)\b/.test(raw)) { sim = 'orbit'; simLabel = 'ORBIT' }
        else if (/\b(vector|vectors|vector field|force field)\b/.test(raw)) { sim = 'vectors'; simLabel = 'VECTOR FIELD' }
        else if (/\b(dna|double helix|helix|genome|genetic)\b/.test(raw)) { sim = 'dna'; simLabel = 'DNA HELIX' }
        else if (/\b(market|markets|stock|growth|compound|inflation|economy)\b/.test(raw)) { sim = 'market'; simLabel = 'MARKET GROWTH' }
        else if (/\b(graph|plot|function|sine|cosine|sin x|parabola|equation curve)\b/.test(raw)) { sim = 'graph'; simLabel = 'FUNCTION' }
        else if (/\b(wave|waveform|oscillat|ripple|frequency)\b/.test(raw)) { sim = 'wave'; simLabel = 'WAVE' }
        else if (/\b(gravity)\b/.test(raw)) { sim = 'projectile'; simLabel = 'GRAVITY' }
        // require an action verb so we don't fire on casual mentions
        const simVerb = /\b(simulate|simulation|visuali[sz]e|show( me)?|model|demonstrate|graph|plot|spawn)\b/.test(raw)
        if (sim && simVerb) {
          spawnSim(sim, simLabel)
          trackAction(`sim:${sim}`, `SIM ${simLabel}`)
          notify(`SIMULATING · ${simLabel}`, `simulating ${sim}`); return
        }
      }
      // ── OPEN A MEMORY ── aim the pinch-circle at a brain dot, say "open".
      // The dot blooms into a card with that memory's real content. Only fires
      // for "open" + this/it/that/memory/etc — app opens ("open gmail") fall
      // through to the panel openers below.
      if (/\bopen( (this|it|that|up|memory|the memory|node|dot))?\b/.test(raw) &&
          !/\b(notes?|youtube|gmail|email|drive|calendar|spotify|github|code|workspace|web)\b/.test(raw)) {
        if (openMemoryAtHand()) { notify('OPENING MEMORY', false); return }
        // reticle wasn't over a dot — fall through (don't block other intents)
      }
      // ── INSTANT FAST-PATH MAP ── caught before LLM round-trip ─────────
      // Spatial brain — many phrasings
      if (/\b(brain|second brain|my (?:memories|knowledge))\b/.test(raw) &&
          /\b(show|see|lemme|let me|open|bring|pull|gimme|give|summon|spawn|wanna|want|view|display|up|my|the)\b/.test(raw) &&
          !/\b(close|dismiss|hide|get rid|remove|kill)\b/.test(raw)) {
        spawnSpatial('brain'); trackAction('spawn:brain', 'BRAIN'); notify('SUMMONED · BRAIN', false); return
      }
      // Dismiss a hologram — instant. ("close the brain", "get rid of the globe", "dismiss everything")
      const dismissMatch = raw.match(/\b(?:close|dismiss|hide|get rid of|remove|kill|delete|put away|take away)\s+(?:the |my |this )?(brain|mind|globe|earth|world|planet|cube|box|sphere|ball|donut|torus|ring|everything|all|it|this|that)\b/)
      if (dismissMatch) {
        execute({ kind: 'unsummon', target: dismissMatch[1] } as Intent); return
      }
      // ── YOUTUBE ── "open youtube and search lofi" / "youtube lofi" /
      // "play lofi on youtube" / (with a YT tab open) "search lofi".
      // Query is CLEANED so a run-on sentence never becomes the search. If a
      // YouTube tab is already open, the search goes INTO that tab.
      {
        const existingYt = [...panels.current].reverse().find(p => !p.dying && p.type === 'youtube')
        const mentionsYt = /\byoutube\b/.test(raw)
        const isSearchVerb = /\b(search|play|find|look up|put on|watch)\b/.test(raw)
        if (mentionsYt || (existingYt && isSearchVerb && !/\b(google|web|notes?|gmail|drive|calendar|github|spotify)\b/.test(raw))) {
          const q = cleanQuery(raw)
          if (existingYt && q) {
            // refine the open tab in place — re-resolves the video/results
            existingYt.query = q; existingYt.url = undefined
            existingYt.title = TITLES.youtube; existingYt.reading = undefined; existingYt.readText = undefined
            ytVideoIds.delete(existingYt.id)
            notify(`YOUTUBE · ${q}`, `searching ${q} on youtube`); force(); return
          }
          const hh = getHand()
          const px = hh.present > 0.4 ? (hh.ix * 0.5 + 0.5) * window.innerWidth : 0
          const py = hh.present > 0.4 ? (0.5 - hh.iy * 0.5) * window.innerHeight : 0
          panels.current.push(spawn('youtube', q || undefined, px, py))
          notify(`YOUTUBE${q ? ' · ' + q : ''}`, q ? `youtube, ${q}` : 'youtube'); force(); return
        }
      }
      // Generic spawn (more verbs, more aliases)
      // Quick panel openers (skip LLM entirely)
      const openPanelMatch = raw.match(/\b(?:open|show me|bring up|pull up|gimme|new)\s+(?:a |the |my |me a )?(notes?|note|memory|code|coding|workspace|gmail|email|drive|calendar|spotify|github)\b/)
      if (openPanelMatch) {
        const w = openPanelMatch[1]
        const h = getHand()
        const px = h.present > 0.4 ? (h.ix * 0.5 + 0.5) * window.innerWidth : 0
        const py = h.present > 0.4 ? (0.5 - h.iy * 0.5) * window.innerHeight : 0
        const openApp = (url: string, label: string) => {
          fetch('/api/system', { method: 'POST', headers: { 'Content-Type': 'application/json' },
            body: JSON.stringify({ action: 'open_url', url }) }).catch(()=>{})
          trackAction(`app:${label}`, label.toUpperCase(), { url })
          notify(`OPENING · ${label}`, false)
        }
        if (/note/.test(w)) { panels.current.push(spawn('notes', undefined, px, py)); trackAction('panel:notes', 'NOTES'); notify('NOTES', false) }
        else if (/memor/.test(w)) { panels.current.push(spawn('memory', undefined, px, py)); trackAction('panel:memory', 'MEMORY'); notify('MEMORY', false) }
        else if (/cod|workspace/.test(w)) { panels.current.push(spawn('code', undefined, px, py)); trackAction('panel:code', 'CODE'); notify('CODE', false) }
        else if (/youtube/.test(w)) { panels.current.push(spawn('youtube', undefined, px, py)); trackAction('panel:youtube', 'YOUTUBE'); notify('YOUTUBE', false) }
        else if (/gmail|email/.test(w)) openApp('https://mail.google.com', 'gmail')
        else if (/drive/.test(w)) openApp('https://drive.google.com', 'drive')
        else if (/calendar/.test(w)) openApp('https://calendar.google.com', 'calendar')
        else if (/spotify/.test(w)) openApp('https://open.spotify.com', 'spotify')
        else if (/github/.test(w)) openApp('https://github.com', 'github')
        force(); return
      }
      // Quick search aliases — instant google (query cleaned of run-on speech)
      const searchMatch = raw.match(/^(?:search|google|look up|find me|find|look)\s+(.+)$/)
      if (searchMatch && !/youtube/.test(raw)) {
        const q = cleanQuery(raw)
        if (q.length > 0) {
          const h = getHand()
          const px = h.present > 0.4 ? (h.ix * 0.5 + 0.5) * window.innerWidth : 0
          const py = h.present > 0.4 ? (0.5 - h.iy * 0.5) * window.innerHeight : 0
          panels.current.push(spawn('web', q, px, py,
            `https://www.google.com/search?igu=1&q=${encodeURIComponent(q)}`))
          trackAction('search', `SEARCH ${q}`, { q })
          notify(`SEARCHING · ${q}`, false); force(); return
        }
      }
      // Bigger / smaller — scales the focused 3D object FIRST (no gesture
      // needed), else the focused panel. "way bigger" = stronger nudge.
      if (/\b(make it )?(?:bigger|larger|grow|enlarge|scale up|zoom in)\b/.test(raw) && !/search|google|youtube|open/.test(raw)) {
        const mul = /\b(way|much|a lot)\b/.test(raw) ? 1.9 : 1.35
        if (nudgeFocusedScale(mul)) { notify('BIGGER', false); return }
        const p = (locked.current != null && panels.current.find(x => x.id === locked.current)) ||
                  panels.current[panels.current.length - 1]
        if (p) { p.scale = Math.min(3.6, p.scale * mul); notify('BIGGER', false); force() }
        return
      }
      if (/\b(make it )?(?:smaller|shrink|scale down|zoom out)\b/.test(raw) && !/search|google|youtube|open/.test(raw)) {
        const mul = /\b(way|much|a lot)\b/.test(raw) ? 0.55 : 0.75
        if (nudgeFocusedScale(mul)) { notify('SMALLER', false); return }
        const p = (locked.current != null && panels.current.find(x => x.id === locked.current)) ||
                  panels.current[panels.current.length - 1]
        if (p) { p.scale = Math.max(0.4, p.scale * mul); notify('SMALLER', false); force() }
        return
      }

      const spawnMatch = raw.match(/\b(?:summon|spawn|show me|show|see|lemme see|let me see|wanna see|give me|gimme|bring up|pull up|conjure|create|drop|materiali[sz]e|appear|view|display)\s+(?:a |the |an |me a |my )?(brain|globe|earth|world|planet|cube|box|sphere|ball|donut|torus|ring)\b/)
      if (spawnMatch) {
        const w = spawnMatch[1]
        const t: SpatialType =
          /brain/.test(w) ? 'brain'
          : /globe|earth|world|planet/.test(w) ? 'globe'
          : /cube|box/.test(w) ? 'cube'
          : /sphere|ball/.test(w) ? 'sphere'
          : 'torus'
        spawnSpatial(t); notify(`SUMMONED · ${t.toUpperCase()}`, `${t}`); return
      }

      // Spatial-mode toggles — fuzzed for common STT slips.
      if (/\b(stretch(ed|ing|es)?|stress|stretchy|search|scratch|s?cratch|stretch it|stretch this|expand|enlarge|zoom in)\b/.test(raw)) {
        setSpatialMode('stretch'); notify('MODE · STRETCH — move hands apart', 'stretch'); return
      }
      if (/\b(rotate|rotated|rotating|spin|spinning|spin it|turn it|twist)\b/.test(raw)) {
        setSpatialMode('rotate'); notify('MODE · ROTATE — twist hands', 'rotate'); return
      }
      if (/\b(pluck|pluck(ed|ing)?|plug|pull(?: out| one)?|grab (?:a|one) (?:memory|particle|node))\b/.test(raw)) {
        setSpatialMode('pluck'); notify('MODE · PLUCK — pinch into the brain', 'pluck one'); return
      }
      // Brain spotlight — isolate a semantic cluster.
      const spotMatch = raw.match(/\b(?:show|isolate|focus on|highlight|just|only) (?:me )?(?:my |the )?(goals?|projects?|people|friends?|coding|ideas?|sessions?|journal|fitness|notes?|memor(?:y|ies))\b/)
      if (spotMatch) {
        const w = spotMatch[1]
        const k: CategoryKey =
          /goal/.test(w) ? 'goals'
          : /project/.test(w) ? 'projects'
          : /people|friend/.test(w) ? 'people'
          : /cod/.test(w) ? 'coding'
          : /idea/.test(w) ? 'ideas'
          : /session/.test(w) ? 'sessions'
          : /journal/.test(w) ? 'journal'
          : /fit/.test(w) ? 'fitness'
          : 'notes'
        setBrainSpotlight(k)
        notify(`SHOWING · ${k.toUpperCase()}`, k); return
      }
      if (/\b(show (?:everything|all|the whole brain)|clear (?:focus|spotlight)|reset (?:brain|view))\b/.test(raw)) {
        setBrainSpotlight(null); notify('FULL BRAIN', false); return
      }
      if (/\b(freeze|frozen|lock it|hold it)\b/.test(raw)) {
        setSpatialMode('free'); notify('FROZEN — say "stretch" again to keep going', 'frozen'); return
      }
      if (/\b(release|let go|free|done|exit|stop( that)?|cancel( mode)?|relief|police)\b/.test(raw)) {
        setSpatialMode('free'); notify('RELEASED', 'released'); return
      }
      // Autonomous-mode toggle (instant, no LLM round-trip).
      if (/\b(go autonomous|unsupervised|full auto|autonomous mode|you don'?t (need|have) to ask|stop asking|just do it from now)\b/.test(raw)) {
        autoMode.current = true; notify('AUTONOMOUS', 'autonomous mode on'); return
      }
      if (/\b(ask me first|supervised|confirm with me|check with me first)\b/.test(raw)) {
        autoMode.current = false; notify('SUPERVISED', 'i will ask first'); return
      }
      // Spoken confirmation for a pending gated step.
      if (pendingBrowse.current || pendingAgent.current) {
        if (/\b(yes|yeah|yep|confirm|do it|go ahead|proceed|sure)\b/.test(raw)) {
          if (pendingAgent.current) { const g = pendingAgent.current; pendingAgent.current = null; runAgent(g, true); return }
          const pb = pendingBrowse.current!; pendingBrowse.current = null
          runBrowse(pb, true); return
        }
        if (/\b(no|cancel|stop|don'?t|abort|nevermind|never mind)\b/.test(raw)) {
          pendingBrowse.current = null; pendingAgent.current = null
          notify('CANCELLED', 'cancelled'); return
        }
      }
      try {
        const ctl = new AbortController()
        const to = window.setTimeout(() => ctl.abort(), 2200)
        const res = await fetch('/api/intent', {
          method: 'POST', signal: ctl.signal,
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            transcript: text,
            panels: panels.current.filter(p => !p.dying)
              .map(p => ({ id: p.id, type: p.type, query: p.query, url: p.url })),
            lockedId: locked.current,
            focusedId: targetPanel()?.id ?? null,
            lastClosed: lastClosed.current,
          }),
        })
        window.clearTimeout(to)
        const data = await res.json()
        if (data && data.kind && data.kind !== 'none') {
          execute({
            kind: data.kind, type: data.type, q: data.query,
            url: data.url, scaleMul: data.scaleMul, all: data.all,
            action: data.action, seek: data.seek,
            instruction: data.instruction, summarize: data.summarize,
            goal: data.goal, target: data.target,
          } as Intent)
        }
        return                                  // LLM decided (incl. "none")
      } catch {
        // Backend unreachable → conservative regex fallback so it still works
        const i = buildIntent(text)
        if (!i) return
        if (i.kind === 'create' && !hasWake && conf > 0 && conf < 0.35) return
        execute(i)
      }
    }

    rec.onresult = (e: SREvent) => {
      // Live subtitle = ONLY the latest result (current utterance), so the
      // line stays short and snappy instead of growing.
      const last = e.results[e.results.length - 1]
      if (last && last[0]) {
        window.dispatchEvent(new CustomEvent('corvus_ws', {
          detail: { type: 'transcript', data: { text: last[0].transcript.trim() } },
        }))
      }
      // Only ACT on FINAL results.
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i]
        if (r && r.isFinal) void act(r[0].transcript, r[0].confidence ?? 1)
      }
    }
    rec.onerror = () => {}
    rec.onend = () => { try { rec.start() } catch { /* already stopped */ } }
    try { rec.start() } catch { /* needs user gesture on some browsers */ }
    return () => { rec.onend = null; try { rec.stop() } catch { /* noop */ } }
  }, [])

  // While a spatial mode is active, keep the status banner LIVE so the user
  // can see what's happening (e.g. STRETCH · 1.5× as they move hands apart).
  useEffect(() => {
    const id = window.setInterval(() => {
      const m = getSpatialMode()
      if (m === 'stretch') setStatus(`STRETCH · ${getFocusedScale().toFixed(2)}× — move hands apart`)
      else if (m === 'rotate') setStatus(`ROTATE — twist your hands`)
      else if (m === 'pluck') setStatus(`PLUCK — pinch into the brain`)
    }, 120)
    return () => window.clearInterval(id)
  }, [])

  // ── Dev fallback: keys to summon without speaking ────────────────────────
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      const map: Record<string, { t: PanelType; u?: string }> = {
        '1': { t: 'youtube' }, '2': { t: 'notes' }, '3': { t: 'memory' },
        '4': { t: 'code' },
        '5': { t: 'web', u: 'https://www.google.com/search?igu=1&q=corvus' },
      }
      if (map[e.key]) {
        const hnd = getHand()
        const present = hnd.present > 0.4
        panels.current.push(spawn(
          map[e.key].t, undefined,
          present ? (hnd.ix * 0.5 + 0.5) * window.innerWidth : 0,
          present ? (0.5 - hnd.iy * 0.5) * window.innerHeight : 0,
          map[e.key].u,
        ))
        force()
      } else if (e.key === '0') {
        const p = panels.current[panels.current.length - 1]; if (p) { p.dying = true; force() }
      } else if (e.key === 'b') { spawnSpatial('brain') }
      else if (e.key === 'g') { spawnSpatial('globe') }
      else if (e.key === 'c') { spawnSpatial('cube') }
      else if (e.key === 'x') { dismissLastSpatial() }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  }, [])

  // ── Physics loop: grab / drag / throw / dismiss ──────────────────────────
  useEffect(() => {
    let raf = 0
    const tick = () => {
      const now = performance.now()
      const h = getHand()
      const present = h.present > 0.4
      const hx = (h.x * 0.5 + 0.5) * window.innerWidth
      const hy = (0.5 - h.y * 0.5) * window.innerHeight
      const dt = last.current.t ? Math.min(0.05, (now - last.current.t) / 1000) : 0.016

      // hand screen velocity (for throw)
      const hvx = last.current.t ? (hx - last.current.hx) / dt : 0
      const hvy = last.current.t ? (hy - last.current.hy) / dt : 0

      const hB = getHandB()
      // CONFIRMED grip (closing your hand) — not raw pinch. Nothing on a panel
      // moves or resizes unless you actually close your hand(s) on it.
      const pinching = h.grip > 0.5
      const releasing = h.grip < 0.5
      const bothGripping = h.grip > 0.5 && hB.grip > 0.5

      let anyHover = false

      // ── Two-hand resize ── ONLY when BOTH hands are CLOSED (gripping) and at
      // least one is over the panel. Just having both hands in frame does NOT
      // resize anything (that was the "it stretches on its own" bug).
      const sk = getSkeleton()
      const span = (sk.a && sk.b)
        ? Math.hypot(sk.a[0].x - sk.b[0].x, sk.a[0].y - sk.b[0].y) : -1
      const twoHands = span >= 0 && bothGripping
      const R = resize.current
      if (twoHands) {
        if (R.id == null) {
          if (!R.since) R.since = now
          if (now - R.since > 120) {
            const bx = (hB.x * 0.5 + 0.5) * window.innerWidth
            const by = (0.5 - hB.y * 0.5) * window.innerHeight
            let tgt = held.current != null
              ? panels.current.find(p => p.id === held.current) || null : null
            if (!tgt) {
              for (let i = panels.current.length - 1; i >= 0; i--) {
                const p = panels.current[i]
                if (p.dying || p.frozen) continue
                const inA = Math.abs(hx - p.x) < p.w / 2 + 40 && Math.abs(hy - p.y) < p.h / 2 + 40
                const inB = Math.abs(bx - p.x) < p.w / 2 + 40 && Math.abs(by - p.y) < p.h / 2 + 40
                if (inA || inB) { tgt = p; break }
              }
            }
            // NO "fall back to any panel" — you must have a hand over one.
            if (tgt) { R.id = tgt.id; R.baseSpan = span; R.baseScale = tgt.scale }
          }
        } else {
          const tgt = panels.current.find(p => p.id === R.id)
          if (tgt) {
            const ratio = span / (R.baseSpan || 0.001)
            if (ratio < 0.93 || ratio > 1.07) {
              const want = Math.max(0.4, Math.min(3.6, R.baseScale * ratio))
              tgt.scale += (want - tgt.scale) * (1 - Math.pow(0.05, dt))
            }
          } else { R.id = null }
        }
      } else {
        R.id = null; R.since = 0
      }

      // acquire grab (single-hand only — two hands = resize, not grab)
      if (!twoHands && present && pinching && held.current === null) {
        // topmost panel under the hand
        for (let i = panels.current.length - 1; i >= 0; i--) {
          const p = panels.current[i]
          if (p.dying || p.frozen) continue          // frozen = unmovable
          if (Math.abs(hx - p.x) < p.w / 2 + 28 && Math.abs(hy - p.y) < p.h / 2 + 28) {
            held.current = p.id
            p.grabbed = true
            p.offX = p.x - hx
            p.offY = p.y - hy
            // bring to front
            panels.current.splice(i, 1)
            panels.current.push(p)
            break
          }
        }
      }

      hoverId.current = null
      for (const p of panels.current) {
        const el = nodes.current.get(p.id)
        if (p.frozen) {
          // pinned: no grab, no inertia, no drift — it stays put
          p.grabbed = false; p.vx = 0; p.vy = 0
        } else if (p.grabbed && held.current === p.id) {
          if (releasing || !present) {
            p.grabbed = false
            held.current = null
            p.vx = hvx; p.vy = hvy
            // hard throw → dismiss (remember it so "reopen it" works)
            if (Math.hypot(hvx, hvy) > 1700) {
              lastClosed.current = { type: p.type, query: p.query, url: p.url }
              p.dying = true
              if (locked.current === p.id) locked.current = null
            }
          } else {
            const tx = hx + p.offX, ty = hy + p.offY
            const k = 1 - Math.pow(0.0009, dt)        // weighted follow
            const nx = p.x + (tx - p.x) * k
            const ny = p.y + (ty - p.y) * k
            p.vx = (nx - p.x) / dt; p.vy = (ny - p.y) / dt
            p.x = nx; p.y = ny
          }
        } else if (!p.dying) {
          // free inertia, gentle damping; soft-stay where dropped
          p.x += p.vx * dt; p.y += p.vy * dt
          p.vx *= Math.pow(0.12, dt); p.vy *= Math.pow(0.12, dt)
          // off-screen → dissolve
          if (p.x < -p.w || p.x > window.innerWidth + p.w ||
              p.y < -p.h || p.y > window.innerHeight + p.h) {
            lastClosed.current = { type: p.type, query: p.query, url: p.url }
            p.dying = true
            if (locked.current === p.id) locked.current = null
          }
        }

        const hover = present && !p.dying &&
          Math.abs(hx - p.x) < p.w / 2 + 28 && Math.abs(hy - p.y) < p.h / 2 + 28
        if (hover) { anyHover = true; hoverId.current = p.id }

        if (el) {
          const age = Math.min(1, (now - p.born) / 420)
          const intro = 1 - Math.pow(1 - age, 3)            // ease-out spawn
          const die = p.dying ? 1 : 0
          const tilt = Math.max(-5, Math.min(5, (p.x - window.innerWidth / 2) / window.innerWidth * 10))
          const scale = (0.86 + intro * 0.14) * (p.grabbed ? 1.025 : 1)
            * (1 - die * 0.1) * p.scale
          el.style.transform =
            `translate(${p.x - p.w / 2}px, ${p.y - p.h / 2}px) perspective(1700px) rotateY(${-tilt}deg) scale(${scale})`
          el.style.opacity = `${(p.dying ? 0 : intro) }`
          el.style.boxShadow = p.grabbed
            ? '0 0 0 1px rgba(232,176,104,0.32), 0 24px 70px rgba(0,0,0,0.55)'
            : locked.current === p.id
            ? '0 0 0 1px rgba(232,176,104,0.40), 0 24px 72px rgba(0,0,0,0.50)'
            : '0 0 0 1px rgba(255,255,255,0.06), 0 22px 70px rgba(0,0,0,0.50)'
        }
      }

      // stamp + retire dead panels once their fade completes
      for (const p of panels.current) if (p.dying && !p.dyingSince) p.dyingSince = now
      const before = panels.current.length
      panels.current = panels.current.filter(
        p => !(p.dyingSince && now - p.dyingSince > 400))
      if (panels.current.length !== before) force()

      spatial.hovering = anyHover
      spatial.grabbed = held.current !== null

      last.current = { hx, hy, t: now, pinch: h.pinch }
      raf = requestAnimationFrame(tick)
    }
    raf = requestAnimationFrame(tick)
    return () => cancelAnimationFrame(raf)
  }, [])

  return (
    <div style={{ position: 'fixed', inset: 0, zIndex: 5, pointerEvents: 'none' }}>
      {/* fast acknowledgement line — top-centre, fades on its own */}
      <div style={{
        position: 'fixed', top: 64, left: '50%', transform: 'translateX(-50%)',
        zIndex: 9, pointerEvents: 'none',
        fontFamily: "-apple-system, 'Inter', 'Segoe UI', system-ui, sans-serif",
        fontSize: 11, letterSpacing: 2.6, fontWeight: 500,
        color: 'rgba(232,232,236,0.92)',
        background: status ? 'rgba(14,14,16,0.55)' : 'transparent',
        padding: status ? '6px 14px' : 0, borderRadius: 4,
        border: status ? '1px solid rgba(255,255,255,0.07)' : 'none',
        backdropFilter: status ? 'blur(14px)' : 'none',
        opacity: status ? 1 : 0, transition: 'opacity .25s ease',
      }}>{status}</div>
      {panels.current.map(p => (
        <div
          key={p.id}
          ref={el => { if (el) nodes.current.set(p.id, el); else nodes.current.delete(p.id) }}
          style={{
            position: 'fixed', left: 0, top: 0, width: p.w, height: p.h,
            transformOrigin: 'center', willChange: 'transform, opacity',
            transition: 'opacity .4s ease, box-shadow .35s ease',
            // Linear / Arc restraint: near-black glass, hairline white border,
            // soft long shadow. No holo. No neon. Serious tool.
            background: 'rgba(14,14,16,0.72)',
            backdropFilter: 'blur(26px) saturate(1.1)',
            WebkitBackdropFilter: 'blur(26px) saturate(1.1)',
            border: '1px solid rgba(255,255,255,0.07)',
            borderRadius: 12, overflow: 'hidden',
            fontFamily: "-apple-system, 'Inter', 'Segoe UI', system-ui, sans-serif",
          }}
        >
          <PanelBody
            id={p.id} type={p.type} title={p.title} query={p.query} url={p.url}
            reading={p.reading} readText={p.readText}
            onClose={() => { p.dying = true; force() }}
          />
        </div>
      ))}
    </div>
  )
}

// Real, playable YouTube. The old listType=search embed is deprecated by
// YouTube (always "unavailable"), so we resolve the query → a real video id
// via a keyless search proxy, then embed the no-cookie player (which plays
// inline reliably). Graceful fallback opens the search in a real tab.
function YouTubePanel({ query, panelId }: { query?: string; panelId: number }) {
  const q = (query && query.trim()) || ''
  const [vid, setVid] = useState<string | null>(null)
  const [state, setState] = useState<'loading' | 'ok' | 'fail' | 'idle'>(q ? 'loading' : 'idle')

  useEffect(() => {
    if (!q) { setState('idle'); setVid(null); return }
    let live = true
    setState('loading'); setVid(null)
    // Keyless: read YouTube's own search results through CORS-enabled
    // reader proxies and scrape the first video id. (Official keyless
    // search APIs are all dead; this is what actually works.)
    const yt = `https://www.youtube.com/results?search_query=${encodeURIComponent(q)}`
    const firstId = (txt: string): string | undefined => {
      const m = txt.match(/(?:watch\?v=|"videoId":")([\w-]{11})/)
      return m ? m[1] : undefined
    }
    const tries = [
      // Primary: resolve SERVER-SIDE (no CORS, fast, reliable).
      () => fetch(`/api/yt?q=${encodeURIComponent(q)}`)
        .then(r => r.json()).then(j => j?.videoId || undefined),
      // Fallbacks if the backend is offline: browser CORS proxies.
      () => fetch(`https://r.jina.ai/${yt}`).then(r => r.text()).then(firstId),
      () => fetch(`https://corsproxy.io/?url=${encodeURIComponent(yt)}`)
        .then(r => r.text()).then(firstId),
      () => fetch(`https://api.allorigins.win/raw?url=${encodeURIComponent(yt)}`)
        .then(r => r.text()).then(firstId),
    ]
    ;(async () => {
      for (const t of tries) {
        try {
          const id = await t()
          if (!live) return
          if (id) { setVid(id); setState('ok'); return }
        } catch { /* try next */ }
      }
      if (live) setState('fail')
    })()
    return () => { live = false }
  }, [q])

  const box: React.CSSProperties = {
    position: 'absolute', left: 8, right: 8, top: 42, bottom: 8,
    width: 'calc(100% - 16px)', height: 'calc(100% - 50px)',
    border: 'none', background: '#000', pointerEvents: 'auto',
  }
  if (state === 'ok' && vid) {
    return (
      <iframe
        title="corvus-youtube"
        ref={el => {
          if (el) { ytFrames.set(panelId, el); ytVideoIds.set(panelId, vid) }
          else { ytFrames.delete(panelId); ytVideoIds.delete(panelId) }
        }}
        src={`https://www.youtube-nocookie.com/embed/${vid}?autoplay=1&modestbranding=1&rel=0&enablejsapi=1`}
        allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
        allowFullScreen
        style={box}
      />
    )
  }
  return (
    <div style={{ ...box, display: 'flex', flexDirection: 'column',
      alignItems: 'center', justifyContent: 'center', gap: 12,
      fontFamily: "'Share Tech Mono', monospace", color: 'rgba(196,219,238,0.7)', fontSize: 12 }}>
      {state === 'idle'
        ? <span style={{ opacity: 0.7 }}>say: “search this for …”</span>
        : state === 'loading'
        ? <span>searching “{q}” …</span>
        : <>
            <span style={{ color: 'rgba(232,176,104,0.85)' }}>couldn’t embed inline</span>
            <a href={`https://www.youtube.com/results?search_query=${encodeURIComponent(q)}`}
               target="_blank" rel="noreferrer"
               style={{ color: '#6FB8E8', pointerEvents: 'auto' }}>
              open “{q}” on YouTube ↗
            </a>
          </>}
    </div>
  )
}

// Muted accents only — the chrome stays mono. Color is a tiny signal,
// not the identity. Linear / Arc / Nothing OS palette.
const ACCENT: Record<PanelType, string> = {
  youtube: '#ff5e57',   // a single warm dot
  notes:   '#e8b068',   // muted amber
  memory:  '#cccccc',   // neutral
  code:    '#a8d8b0',   // pale sage
  web:     '#cccccc',   // neutral
}

function PanelBody({ id, type, title, query, url, reading, readText, onClose }: {
  id: number
  type: PanelType; title: string; query?: string; url?: string
  reading?: 'loading' | 'done' | 'fail'; readText?: string
  onClose: () => void
}) {
  const dim = 'rgba(210,222,238,0.5)'
  const ctrl: React.CSSProperties = {
    pointerEvents: 'auto', cursor: 'pointer', color: dim,
    fontSize: 12, lineHeight: 1, padding: '2px 4px',
  }
  return (
    <div style={{ position: 'relative', zIndex: 1, height: '100%',
      display: 'flex', flexDirection: 'column' }}>
      {/* clean minimal header — dot + Title Case + subtle controls */}
      <div style={{
        display: 'flex', alignItems: 'center', gap: 9,
        padding: '11px 13px', flex: '0 0 auto',
        borderBottom: '1px solid rgba(255,255,255,0.06)',
      }}>
        <span style={{ width: 7, height: 7, borderRadius: '50%',
          background: ACCENT[type], boxShadow: `0 0 8px ${ACCENT[type]}` }} />
        <span style={{ fontSize: 13, color: 'rgba(236,242,250,0.92)', fontWeight: 500 }}>
          {title}
        </span>
        {query && <span style={{ fontSize: 12, color: dim, flex: 1,
          overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}>· {query}</span>}
        <span style={{ flex: query ? '0 0 auto' : 1 }} />
        {type === 'web' && url && (
          <a href={url.replace(/[?&]igu=1/, '')} target="_blank" rel="noreferrer"
             style={{ ...ctrl, color: ACCENT.web, textDecoration: 'none' }}>↗</a>
        )}
        <span role="button" onClick={onClose} style={ctrl}>✕</span>
      </div>

      {/* body */}
      <div style={{ position: 'relative', flex: 1, minHeight: 0 }}>
        {reading ? (
          <div style={{ position: 'absolute', inset: 0, padding: 16, overflowY: 'auto',
            pointerEvents: 'auto', fontSize: 13, lineHeight: 1.65,
            color: 'rgba(214,228,244,0.82)', whiteSpace: 'pre-wrap' }}>
            {reading === 'loading' ? 'Reading…'
              : reading === 'fail' ? 'Could not read this page.'
              : readText}
          </div>
        ) : type === 'youtube' ? <YouTubePanel query={query} panelId={id} />
        : type === 'web' ? (
          <iframe
            title="corvus-web"
            src={url || 'https://www.google.com/webhp?igu=1'}
            allow="clipboard-write; encrypted-media; picture-in-picture"
            style={{ position: 'absolute', inset: 0, width: '100%', height: '100%',
              border: 'none', background: '#0a0f17', pointerEvents: 'auto' }}
          />
        ) : (
          <div style={{ padding: 16, fontSize: 13, color: dim, lineHeight: 1.8 }}>
            {type === 'notes' && (
              <div style={{ whiteSpace: 'pre-wrap', color: 'rgba(214,228,244,0.78)' }}>
                Key takeaways{'\n'}— {'\n'}— {'\n'}— </div>
            )}
            {type === 'memory' && (
              <div style={{ position: 'relative', height: '100%', minHeight: 160 }}>
                {Array.from({ length: 18 }).map((_, i) => {
                  const a = i / 18 * Math.PI * 2, r = 60 + (i % 4) * 16
                  return <div key={i} style={{ position: 'absolute',
                    left: `calc(50% + ${Math.cos(a) * r}px)`, top: `calc(46% + ${Math.sin(a) * r * 0.7}px)`,
                    width: i % 5 ? 4 : 7, height: i % 5 ? 4 : 7, borderRadius: '50%',
                    background: i % 3 ? 'rgba(110,184,232,0.8)' : 'rgba(232,176,104,0.85)' }} />
                })}
              </div>
            )}
            {type === 'code' && (
              <pre style={{ margin: 0, color: 'rgba(150,200,235,0.7)',
                fontFamily: 'ui-monospace, monospace' }}>{`function corvus() {
  return "ready"
}`}</pre>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
