import { useCallback, useState } from 'react'
import { ApiError, askAudio, askText } from '../api/client'
import type { Lang, Reply } from '../api/types'

export type Message =
  | { id: number; role: 'user'; kind: 'text' | 'voice'; text: string; forwarded: boolean }
  | { id: number; role: 'verity'; reply: Reply; retry?: () => void }

const SLOW_AFTER_MS = 4000
let nextId = 1

function errorReply(e: unknown): Reply {
  const message = e instanceof ApiError ? e.message : 'Sorry, something went wrong. Please try again.'
  return { type: 'error', card_id: null, lang: null, text: message, source: null, audio_url: null, score: null, refused: true }
}

/** The conversation lives in memory only. Nothing a person types is saved anywhere. */
export function useConversation() {
  const [messages, setMessages] = useState<Message[]>([])
  const [pending, setPending] = useState(false)
  const [slow, setSlow] = useState(false)
  const [busy, setBusy] = useState(false)

  const exec = useCallback(async function run(call: () => Promise<Reply>, guard = true): Promise<void> {
    if (guard && busy) return
    setBusy(true)
    setPending(true)
    setSlow(false)
    const timer = setTimeout(() => setSlow(true), SLOW_AFTER_MS)
    let reply: Reply
    try {
      reply = await call()
    } catch (e) {
      reply = errorReply(e)
    }
    clearTimeout(timer)
    const id = nextId++
    const retry =
      reply.type === 'error'
        ? () => {
            setMessages((cur) => cur.filter((m) => m.id !== id))
            void run(call, false)
          }
        : undefined
    setMessages((cur) => [...cur, { id, role: 'verity', reply, retry }])
    setPending(false)
    setSlow(false)
    setBusy(false)
  }, [busy])

  const send = useCallback(
    (text: string, lang: Lang | '', forwarded: boolean) => {
      if (busy) return
      setMessages((cur) => [...cur, { id: nextId++, role: 'user', kind: 'text', text, forwarded }])
      void exec(() => askText(text, lang, forwarded), false)
    },
    [busy, exec],
  )

  const sendVoice = useCallback(
    (audio: Blob, filename: string) => {
      if (busy) return
      setMessages((cur) => [
        ...cur,
        { id: nextId++, role: 'user', kind: 'voice', text: 'Voice question', forwarded: false },
      ])
      void exec(() => askAudio(audio, filename), false)
    },
    [busy, exec],
  )

  const clear = useCallback(() => {
    if (!busy) setMessages([])
  }, [busy])

  return { messages, pending, slow, busy, send, sendVoice, clear }
}
