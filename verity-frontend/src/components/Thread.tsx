import { useEffect, useRef } from 'react'
import type { Message } from '../hooks/useConversation'
import { AnswerCard } from './AnswerCard'
import { Icon } from './Icon'
import { Logo } from './Logo'
import { Typing } from './Typing'

interface Props {
  messages: Message[]
  pending: boolean
  slow: boolean
}

export function Thread({ messages, pending, slow }: Props) {
  const questionRef = useRef<HTMLDivElement>(null)
  const lastQuestionId = messages.findLast((m) => m.role === 'user')?.id

  // Put the latest question at the top of the chat, so its answer is read from the start.
  useEffect(() => {
    const question = questionRef.current
    const box = question?.closest('[data-thread]')
    if (question && box) {
      box.scrollTop += question.getBoundingClientRect().top - box.getBoundingClientRect().top - 12
    }
  }, [messages.length, pending])

  return (
    <div className="space-y-4">
      <div className="space-y-4" role="log" aria-live="polite" aria-label="Conversation">
        {messages.map((m) =>
          m.role === 'user' ? (
            <div key={m.id} ref={m.id === lastQuestionId ? questionRef : undefined} className="flex animate-rise justify-end">
              <p className="max-w-[85%] rounded-2xl rounded-tr-sm bg-forest px-4 py-2.5 whitespace-pre-line break-words text-white">
                {m.kind === 'voice' ? (
                  <span className="inline-flex items-center gap-2"><Icon name="mic" className="size-4" /> Voice question</span>
                ) : (
                  m.text
                )}
              </p>
            </div>
          ) : (
            <div key={m.id} className="flex items-start gap-3">
              <Logo className="hidden size-8 shrink-0 sm:block" />
              <div className="min-w-0 flex-1">
                <AnswerCard reply={m.reply} onRetry={m.retry} />
              </div>
            </div>
          ),
        )}
      </div>
      {pending && <Typing slow={slow} />}
    </div>
  )
}
