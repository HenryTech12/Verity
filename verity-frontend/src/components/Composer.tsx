import { useState, type KeyboardEvent } from 'react'
import { MAX_RECORD_SECONDS, useRecorder, type Recording } from '../hooks/useRecorder'
import { Icon } from './Icon'

const MAX_CHARS = 500

interface Props {
  busy: boolean
  onSend: (text: string) => void
  onVoice: (rec: Recording) => void
  /** Colour of the small print, which differs on the dark hero. */
  noteClassName?: string
}

export function Composer({ busy, onSend, onVoice, noteClassName = 'text-muted' }: Props) {
  const [text, setText] = useState('')
  const recorder = useRecorder(onVoice)

  function submit() {
    const trimmed = text.trim()
    if (!trimmed || busy) return
    onSend(trimmed)
    setText('')
  }

  function onKeyDown(e: KeyboardEvent<HTMLTextAreaElement>) {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault()
      submit()
    }
  }

  return (
    <div>
      {recorder.recording ? (
        <div
          ref={(el) => el?.scrollIntoView?.({ block: 'nearest' })}
          role="status"
          className="flex flex-wrap items-center gap-3 rounded-3xl border border-line bg-surface p-3 text-ink"
        >
          <span className="grid size-11 shrink-0 place-items-center rounded-full bg-red-600 text-white animate-pulse-ring">
            <Icon name="mic" />
          </span>
          <div className="min-w-0 flex-1">
            <p className="font-semibold">Listening… {recorder.seconds}s</p>
            <p className="text-sm text-muted">Speak, then tap Send. Up to {MAX_RECORD_SECONDS} seconds.</p>
          </div>
          <div className="flex w-full justify-end gap-2 sm:w-auto">
            <button type="button" onClick={recorder.cancel} className="min-h-11 rounded-full px-4 text-sm font-semibold hover:bg-soft">
              Cancel
            </button>
            <button type="button" onClick={recorder.stop} className="min-h-11 rounded-full bg-lime px-5 text-sm font-semibold text-forest-deep hover:bg-lime-hover">
              Send
            </button>
          </div>
        </div>
      ) : (
        <div className="flex items-end gap-1.5 rounded-[1.75rem] border border-line bg-surface p-1.5 text-ink shadow-sm focus-within:ring-2 focus-within:ring-lime">
          <label htmlFor="question" className="sr-only">Your question</label>
          <textarea
            id="question"
            rows={1}
            maxLength={MAX_CHARS}
            value={text}
            onChange={(e) => setText(e.target.value)}
            onKeyDown={onKeyDown}
            enterKeyHint="send"
            placeholder="Ask a question…"
            className="field-sizing-content block max-h-32 min-h-11 min-w-0 flex-1 resize-none bg-transparent px-3 py-2.5 text-base outline-none placeholder:text-muted"
          />
          {recorder.supported && (
            <button
              type="button"
              onClick={recorder.start}
              disabled={busy}
              aria-label="Ask by voice"
              title="Ask by voice"
              className="grid size-11 shrink-0 place-items-center rounded-full bg-soft hover:bg-tint disabled:opacity-50"
            >
              <Icon name="mic" />
            </button>
          )}
          <button
            type="button"
            onClick={submit}
            disabled={busy || !text.trim()}
            aria-label="Send question"
            className="flex h-11 min-w-11 shrink-0 items-center justify-center gap-2 rounded-full bg-lime px-3 font-semibold text-forest-deep hover:bg-lime-hover disabled:cursor-not-allowed sm:px-5"
          >
            <span className="hidden sm:inline">Ask</span>
            <Icon name="send" />
          </button>
        </div>
      )}

      {recorder.error && (
        <p role="alert" className="mt-2 rounded-xl bg-red-50 px-3 py-2 text-sm text-red-900">{recorder.error}</p>
      )}

      <p className={`mt-2 flex justify-between gap-3 px-2 text-xs ${noteClassName}`}>
        <span>{recorder.supported ? 'Voice questions are sent to a speech service to be turned into text.' : 'Please don’t type personal details.'}</span>
        {text.length > MAX_CHARS - 100 && <span>{text.length}/{MAX_CHARS}</span>}
      </p>
    </div>
  )
}
