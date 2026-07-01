import { useEffect, useRef, useState } from 'react'

interface Props {
  partialTranscript: string
  finalTranscript:   string
  state:             string
}

export function LiveCaptions({ partialTranscript, finalTranscript, state }: Props) {
  const [visible, setVisible] = useState(false)
  const [displayText, setDisplayText] = useState('')
  const hideTimer = useRef<ReturnType<typeof setTimeout> | null>(null)

  const isListening = state === 'listening'

  useEffect(() => {
    if (hideTimer.current) clearTimeout(hideTimer.current)

    const text = partialTranscript || (isListening ? finalTranscript : '')
    if (text) {
      setDisplayText(text)
      setVisible(true)
    } else if (!isListening) {
      // Fade out after a short hold when listening stops
      hideTimer.current = setTimeout(() => setVisible(false), 600)
    }

    return () => { if (hideTimer.current) clearTimeout(hideTimer.current) }
  }, [partialTranscript, finalTranscript, isListening])

  if (!visible && !displayText) return null

  return (
    <div className={`live-captions ${visible ? 'lc-show' : 'lc-hide'}`}>
      <div className="lc-bar">
        <span className="lc-indicator" />
        <p className="lc-text">{displayText}</p>
      </div>
    </div>
  )
}
