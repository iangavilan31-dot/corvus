// Shared microphone analyser — one AudioContext / AnalyserNode for the whole
// reactive layer. The orb, frequency ring, and waveform bar all read from
// this so we never open the mic more than once.

export interface AudioBands { bass: number; mid: number; treble: number; level: number }

const bands: AudioBands = { bass: 0, mid: 0, treble: 0, level: 0 }
let analyser: AnalyserNode | null = null
let freq: Uint8Array<ArrayBuffer> | null = null
let wave: Uint8Array<ArrayBuffer> | null = null
let requested = false

export async function ensureMic(): Promise<void> {
  if (requested) return
  requested = true
  try {
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true, video: false })
    const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext
    const ctx = new Ctx()
    const src = ctx.createMediaStreamSource(stream)
    analyser = ctx.createAnalyser()
    analyser.fftSize = 1024
    analyser.smoothingTimeConstant = 0.8
    src.connect(analyser)
    freq = new Uint8Array(analyser.frequencyBinCount)
    wave = new Uint8Array(analyser.fftSize)
    console.log('[CORVUS Audio] mic analyser online')
  } catch (e) {
    console.warn('[CORVUS Audio] mic denied — reactive layer idles only', e)
  }
}

// Call once per frame before reading bands/freq/wave.
export function sampleAudio(): void {
  if (!analyser || !freq || !wave) return
  analyser.getByteFrequencyData(freq)
  analyser.getByteTimeDomainData(wave)
  const n = freq.length
  let b = 0, m = 0, t = 0
  const bEnd = Math.floor(n * 0.08)
  const mEnd = Math.floor(n * 0.40)
  for (let i = 0; i < bEnd; i++) b += freq[i]
  for (let i = bEnd; i < mEnd; i++) m += freq[i]
  for (let i = mEnd; i < n; i++) t += freq[i]
  b /= (bEnd * 255) || 1
  m /= ((mEnd - bEnd) * 255) || 1
  t /= ((n - mEnd) * 255) || 1
  bands.bass   += (b - bands.bass)   * 0.4
  bands.mid    += (m - bands.mid)    * 0.4
  bands.treble += (t - bands.treble) * 0.4
  bands.level   = (bands.bass + bands.mid + bands.treble) / 3
}

export function getBands(): AudioBands { return bands }
export function getFreq(): Uint8Array<ArrayBuffer> | null { return freq }
export function getWave(): Uint8Array<ArrayBuffer> | null { return wave }
export function micActive(): boolean { return analyser !== null }
