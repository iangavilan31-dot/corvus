import { useEffect, useRef, useCallback } from 'react'
import { WsMessage } from '../types/corvus'

type MessageHandler = (msg: WsMessage) => void

const MIN_DELAY = 500
const MAX_DELAY = 30_000

export function useWebSocket(onMessage: MessageHandler) {
  const wsRef          = useRef<WebSocket | null>(null)
  const reconnectTimer = useRef<ReturnType<typeof setTimeout>>()
  const handlerRef     = useRef(onMessage)
  const delayRef       = useRef(MIN_DELAY)
  handlerRef.current   = onMessage

  const connect = useCallback(() => {
    const ws = new WebSocket('ws://localhost:8000/ws')
    wsRef.current = ws

    ws.onopen = () => {
      delayRef.current = MIN_DELAY  // reset backoff on success
    }

    ws.onmessage = (e) => {
      try {
        const msg = JSON.parse(e.data) as WsMessage
        handlerRef.current(msg)
        window.dispatchEvent(new CustomEvent('corvus_ws', { detail: msg }))
      } catch {
        console.warn('[CORVUS] Invalid WS message:', e.data)
      }
    }

    ws.onclose = () => {
      const delay = delayRef.current
      delayRef.current = Math.min(delay * 2, MAX_DELAY)  // exponential backoff
      reconnectTimer.current = setTimeout(connect, delay)
    }

    ws.onerror = () => { /* onclose fires after onerror — no need to handle here */ }
  }, [])

  useEffect(() => {
    connect()
    // Allow any component to send through WS without prop drilling
    const outHandler = (e: Event) => {
      const msg = (e as CustomEvent).detail
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify(msg))
      }
    }
    window.addEventListener('corvus_send', outHandler)
    return () => {
      clearTimeout(reconnectTimer.current)
      wsRef.current?.close()
      window.removeEventListener('corvus_send', outHandler)
    }
  }, [connect])

  const send = useCallback((msg: object) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify(msg))
    }
  }, [])

  return { send }
}
