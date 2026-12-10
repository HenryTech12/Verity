import { useCallback, useEffect, useRef, useState } from 'react'

export const MAX_RECORD_SECONDS = 60 // API limit
const MAX_BYTES = 5 * 1024 * 1024 // API limit

const MIME_CANDIDATES = ['audio/webm;codecs=opus', 'audio/webm', 'audio/ogg;codecs=opus', 'audio/mp4']

function pickMime(): string {
  if (typeof MediaRecorder === 'undefined') return ''
  return MIME_CANDIDATES.find((m) => MediaRecorder.isTypeSupported(m)) ?? ''
}

function extensionFor(mime: string): string {
  if (mime.includes('ogg')) return 'ogg'
  if (mime.includes('mp4')) return 'm4a'
  return 'webm'
}

export interface Recording {
  blob: Blob
  filename: string
}

export function useRecorder(onFinish: (rec: Recording) => void) {
  const [recording, setRecording] = useState(false)
  const [seconds, setSeconds] = useState(0)
  const [error, setError] = useState<string | null>(null)
  const recorderRef = useRef<MediaRecorder | null>(null)
  const streamRef = useRef<MediaStream | null>(null)
  const tickRef = useRef<number | undefined>(undefined)
  const cancelledRef = useRef(false)

  const supported =
    typeof navigator !== 'undefined' &&
    !!navigator.mediaDevices?.getUserMedia &&
    typeof MediaRecorder !== 'undefined'

  const cleanup = useCallback(() => {
    window.clearInterval(tickRef.current)
    streamRef.current?.getTracks().forEach((t) => t.stop())
    streamRef.current = null
    recorderRef.current = null
    setRecording(false)
    setSeconds(0)
  }, [])

  const stop = useCallback(() => {
    if (recorderRef.current && recorderRef.current.state !== 'inactive') recorderRef.current.stop()
  }, [])

  const cancel = useCallback(() => {
    cancelledRef.current = true
    if (recorderRef.current && recorderRef.current.state !== 'inactive') recorderRef.current.stop()
  }, [])

  const start = useCallback(async () => {
    setError(null)
    cancelledRef.current = false
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      streamRef.current = stream
      const mime = pickMime()
      const recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream)
      const chunks: Blob[] = []
      recorder.ondataavailable = (e) => {
        if (e.data.size > 0) chunks.push(e.data)
      }
      recorder.onstop = () => {
        const type = recorder.mimeType || mime || 'audio/webm'
        const blob = new Blob(chunks, { type })
        const skip = cancelledRef.current
        cleanup()
        if (skip) return
        if (blob.size === 0) {
          setError('No sound was recorded. Please try again.')
        } else if (blob.size > MAX_BYTES) {
          setError('That recording is too long. Please keep it under a minute.')
        } else {
          onFinish({ blob, filename: `question.${extensionFor(type)}` })
        }
      }
      recorderRef.current = recorder
      recorder.start()
      setRecording(true)
      const startedAt = Date.now()
      tickRef.current = window.setInterval(() => {
        const s = Math.floor((Date.now() - startedAt) / 1000)
        setSeconds(s)
        if (s >= MAX_RECORD_SECONDS) stop()
      }, 250)
    } catch (e) {
      cleanup()
      const denied = e instanceof DOMException && (e.name === 'NotAllowedError' || e.name === 'SecurityError')
      setError(
        denied
          ? 'Microphone access is blocked. Allow it in your browser settings, or type your question.'
          : 'Could not start the microphone. You can type your question instead.',
      )
    }
  }, [cleanup, onFinish, stop])

  // Release the microphone if the page is left mid-recording.
  useEffect(
    () => () => {
      cancelledRef.current = true
      if (recorderRef.current && recorderRef.current.state !== 'inactive') recorderRef.current.stop()
      streamRef.current?.getTracks().forEach((t) => t.stop())
      window.clearInterval(tickRef.current)
    },
    [],
  )

  return { supported, recording, seconds, error, start, stop, cancel }
}
