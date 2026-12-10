import { useState } from 'react'
import type { Lang } from '../api/types'
import { AnswerCard } from '../components/AnswerCard'
import { Icon } from '../components/Icon'
import { Typing } from '../components/Typing'
import type { useConversation } from '../hooks/useConversation'

const MAX_CHARS = 500

interface Props {
  convo: ReturnType<typeof useConversation>
  lang: Lang | ''
}

export function CheckView({ convo, lang }: Props) {
  const [text, setText] = useState('')
  const [pasteFailed, setPasteFailed] = useState(false)
  const { messages, pending, slow, busy } = convo
  const sent = messages.findLast((m) => m.role === 'user')
  const result = messages.findLast((m) => m.role === 'verity')
  const canPaste = !!navigator.clipboard?.readText

  async function paste() {
    try {
      setText((await navigator.clipboard.readText()).slice(0, MAX_CHARS))
      setPasteFailed(false)
    } catch {
      setPasteFailed(true)
    }
  }

  function check() {
    const trimmed = text.trim()
    if (!trimmed || busy) return
    convo.send(trimmed, lang, true)
    setText('')
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-3xl px-4 py-6">
        <h1 className="text-3xl font-bold">Check a message</h1>
        <p className="mt-1 text-muted">
          Someone forwarded you something about voting? See what INEC’s official documents say before you pass it on.
        </p>

        {sent?.role !== 'user' ? (
          <>
            <div className="mt-5 rounded-3xl border border-line bg-surface p-3 focus-within:border-ink sm:p-4">
              <label htmlFor="forwarded" className="sr-only">Paste the message you received</label>
              <textarea
                id="forwarded"
                rows={6}
                maxLength={MAX_CHARS}
                value={text}
                onChange={(e) => setText(e.target.value)}
                placeholder="Paste the message here…"
                className="block w-full resize-none bg-transparent p-2 text-base outline-none placeholder:text-muted"
              />
              <div className="flex flex-wrap items-center gap-2 border-t border-line pt-3">
                {canPaste && (
                  <button type="button" onClick={() => void paste()} className="inline-flex min-h-11 items-center gap-2 rounded-full border border-line px-4 text-sm font-semibold hover:border-ink">
                    <Icon name="paste" className="size-4" /> Paste
                  </button>
                )}
                <span className="text-xs text-muted">{text.length}/{MAX_CHARS}</span>
                <button
                  type="button"
                  onClick={check}
                  disabled={!text.trim() || busy}
                  className="ml-auto min-h-11 rounded-full bg-brand px-5 text-sm font-semibold text-brand-ink hover:opacity-90 disabled:cursor-not-allowed disabled:opacity-50"
                >
                  Check this message
                </button>
              </div>
            </div>
            {pasteFailed && (
              <p role="alert" className="mt-2 text-sm text-red-800 dark:text-red-300">
                We couldn’t read your clipboard. Press and hold in the box, then choose Paste.
              </p>
            )}
            <p className="mt-3 text-sm text-muted">
              Remove names and phone numbers first. Verity shows official guidance; it doesn’t judge who sent the message.
            </p>
          </>
        ) : (
          <div className="mt-5 space-y-4">
            <figure className="rounded-2xl border border-dashed border-line p-4">
              <figcaption className="text-xs font-semibold text-muted">The message you checked</figcaption>
              <blockquote className="mt-1 whitespace-pre-line break-words">{sent.text}</blockquote>
            </figure>
            {pending && <Typing slow={slow} />}
            {!pending && result?.role === 'verity' && (
              <>
                <AnswerCard reply={result.reply} onRetry={result.retry} />
                <div className="flex flex-wrap gap-2">
                  <button type="button" onClick={convo.clear} className="min-h-11 rounded-full bg-brand px-5 text-sm font-semibold text-brand-ink hover:opacity-90">
                    Check another message
                  </button>
                  <a href="#/ask" className="grid min-h-11 place-items-center rounded-full border border-line px-5 text-sm font-semibold hover:border-ink">
                    Ask a question
                  </a>
                </div>
              </>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
