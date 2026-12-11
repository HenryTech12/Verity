import { Composer } from '../components/Composer'
import { Icon } from '../components/Icon'
import { Logo } from '../components/Logo'
import { Thread } from '../components/Thread'
import { nextQuestions, POPULAR, QUESTIONS, stageOf, STAGES } from '../data/content'
import type { useConversation } from '../hooks/useConversation'

interface Props {
  convo: ReturnType<typeof useConversation>
  done: string[]
  /** A question the person typed. */
  onType: (question: string) => void
  /** One of our suggested questions. */
  onAsk: (question: string) => void
  onOpenStage: (id: string) => void
}

const CHIP = 'inline-flex min-h-9 items-center gap-2 rounded-full border border-line px-3.5 text-left text-sm font-medium hover:border-ink'

const FLOAT = 'absolute flex items-center gap-2 rounded-2xl px-4 py-3 text-sm font-semibold shadow-lg'

/** Floating cards beside the question box. Decoration only. */
function Art() {
  return (
    <div className="relative hidden min-h-60 lg:block" aria-hidden="true">
      <Logo className="absolute top-1/2 left-1/2 size-32 -translate-x-1/2 -translate-y-1/2 rounded-[2rem] shadow-2xl ring-1 ring-white/20" />
      <p className={`${FLOAT} top-1 left-0 bg-white text-forest`}>
        <Icon name="file" className="size-4" /> Source shown
      </p>
      <p className={`${FLOAT} top-10 right-0 bg-white text-forest`}>
        <Icon name="mic" className="size-4" /> Type or speak
      </p>
      <p className={`${FLOAT} right-2 bottom-1 rounded-br-sm bg-lime text-forest-deep`}>Abeg, where I go vote?</p>
    </div>
  )
}

function Home({ convo, done, onType, onAsk, onOpenStage }: Props) {
  const next = STAGES.find((s) => !done.includes(s.id))
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-6xl space-y-7 px-4 py-4 sm:py-6">
        <section className="grid gap-8 rounded-3xl bg-forest p-5 text-white sm:p-8 lg:grid-cols-[1.5fr_1fr] lg:px-12">
          <div className="min-w-0">
            <h1 className="max-w-xl text-3xl leading-tight font-bold sm:text-4xl">
              What do you want to know about voting?
            </h1>
            <p className="mt-2 mb-5 max-w-lg text-white/80">
              Ask in English, Pidgin or Yorùbá. Every answer shows the INEC document it comes from.
            </p>
            <Composer
              busy={convo.busy}
              onSend={onType}
              onVoice={(rec) => convo.sendVoice(rec.blob, rec.filename)}
              noteClassName="text-white/70"
            />
          </div>
          <Art />
        </section>

        <ul className="no-scrollbar -mx-4 flex gap-2 overflow-x-auto px-4 sm:mx-0 sm:flex-wrap sm:px-0" aria-label="Browse by voting step">
          {STAGES.map((s) => (
            <li key={s.id} className="shrink-0">
              <button
                type="button"
                onClick={() => onOpenStage(s.id)}
                className="flex min-h-11 items-center gap-2 rounded-full border border-line bg-surface px-4 text-sm font-semibold hover:border-ink"
              >
                <Icon name={s.icon} className="size-4" />
                {s.title}
              </button>
            </li>
          ))}
        </ul>

        <section aria-labelledby="common">
          <div className="mb-3 flex items-baseline justify-between gap-4">
            <h2 id="common" className="text-xl font-bold sm:text-2xl">Common questions</h2>
            <a href="#/guide" className="shrink-0 text-sm font-semibold hover:underline">See all →</a>
          </div>
          <ul className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
            {POPULAR.map((id) => (
              <li key={id}>
                <button
                  type="button"
                  onClick={() => onAsk(QUESTIONS[id])}
                  disabled={convo.busy}
                  className="group flex h-full w-full items-center gap-3 rounded-2xl border border-line bg-surface p-4 text-left hover:border-ink"
                >
                  <span className="grid size-10 shrink-0 place-items-center rounded-xl bg-tint" aria-hidden="true">
                    <Icon name={stageOf(id)?.icon ?? 'message'} />
                  </span>
                  <span className="min-w-0 flex-1 font-medium">{QUESTIONS[id]}</span>
                  <Icon name="arrow" className="size-4 shrink-0 text-muted transition-transform group-hover:translate-x-0.5" />
                </button>
              </li>
            ))}
          </ul>
        </section>

        <div className="grid gap-3 pb-2 sm:grid-cols-2">
          <a href="#/guide" className="rounded-3xl bg-tint p-5 hover:opacity-90">
            <h2 className="text-lg font-bold">Follow the voting guide</h2>
            <p className="mt-1 text-sm text-muted">
              {done.length === 0
                ? 'Five steps, from registration to results.'
                : next
                  ? `${done.length} of ${STAGES.length} done. Next: ${next.title}.`
                  : 'You’ve gone through every step.'}
            </p>
            <p className="mt-3 inline-flex items-center gap-2 text-sm font-semibold">
              {done.length === 0 ? 'Start' : 'Continue'} <Icon name="arrow" className="size-4" />
            </p>
          </a>
          <a href="#/check" className="rounded-3xl border border-line bg-surface p-5 hover:border-ink">
            <h2 className="text-lg font-bold">Got a forwarded message?</h2>
            <p className="mt-1 text-sm text-muted">Paste it and see what INEC’s documents say about it.</p>
            <p className="mt-3 inline-flex items-center gap-2 text-sm font-semibold">
              Check it <Icon name="arrow" className="size-4" />
            </p>
          </a>
        </div>
      </div>
    </div>
  )
}

function Chat({ convo, done, onType, onAsk, onOpenStage }: Props) {
  const { messages, pending, slow, busy } = convo
  const last = messages.at(-1)
  const reply = !pending && last?.role === 'verity' ? last.reply : null
  const lastCard = messages.findLast((m) => m.role === 'verity' && !!m.reply.card_id)
  const current = lastCard?.role === 'verity' ? stageOf(lastCard.reply.card_id) : undefined
  const asked = messages.flatMap((m) => (m.role === 'user' ? [m.text] : []))
  const stage = stageOf(reply?.card_id)

  return (
    <div className="mx-auto grid h-full max-w-6xl grid-cols-[minmax(0,1fr)] grid-rows-[minmax(0,1fr)] gap-6 px-4 lg:grid-cols-[minmax(0,1fr)_17rem]">
      <div className="flex min-h-0 flex-col">
        <div className="flex items-center justify-between gap-3 py-2">
          <h1 className="text-lg font-bold">Your questions</h1>
          <button
            type="button"
            onClick={convo.clear}
            disabled={busy}
            className="inline-flex min-h-9 items-center gap-2 rounded-full border border-line bg-surface px-3 text-sm font-medium hover:border-ink disabled:opacity-50"
          >
            <Icon name="refresh" className="size-4" /> Start over
          </button>
        </div>

        <div data-thread className="min-h-0 flex-1 overflow-y-auto py-2">
          <Thread messages={messages} pending={pending} slow={slow} />
        </div>

        {reply && reply.type !== 'error' && (
          <section aria-label="Ask next" className="shrink-0 animate-rise pt-2">
            <p className="mb-1.5 text-xs font-semibold text-muted">Ask next</p>
            <ul className="no-scrollbar -mx-4 flex gap-2 overflow-x-auto px-4 sm:mx-0 sm:flex-wrap sm:px-0">
              {nextQuestions(reply.card_id, asked).map((q) => (
                <li key={q} className="shrink-0">
                  <button type="button" onClick={() => onAsk(q)} className={`${CHIP} bg-surface`}>
                    {q}
                  </button>
                </li>
              ))}
              <li className="shrink-0 lg:hidden">
                <button type="button" onClick={() => onOpenStage(stage?.id ?? STAGES[0].id)} className={`${CHIP} bg-tint`}>
                  {stage ? `Guide: ${stage.title}` : 'Voting guide'}
                  <Icon name="arrow" className="size-4" />
                </button>
              </li>
            </ul>
          </section>
        )}

        <div className="shrink-0 py-2">
          <Composer busy={busy} onSend={onType} onVoice={(rec) => convo.sendVoice(rec.blob, rec.filename)} />
        </div>
      </div>

      <aside className="hidden min-h-0 overflow-y-auto py-4 lg:block" aria-label="Voting steps">
        <div className="rounded-3xl border border-line bg-surface p-3">
          <h2 className="px-2 py-1 font-bold">Voting steps</h2>
          <ol className="mt-1">
            {STAGES.map((s, i) => (
              <li key={s.id}>
                <button
                  type="button"
                  onClick={() => onOpenStage(s.id)}
                  className={`flex min-h-11 w-full items-center gap-3 rounded-2xl px-2 text-left text-sm font-medium hover:bg-soft ${
                    current?.id === s.id ? 'bg-tint' : ''
                  }`}
                >
                  <span className={`grid size-7 shrink-0 place-items-center rounded-full text-xs font-bold ${done.includes(s.id) ? 'bg-brand text-brand-ink' : 'bg-soft'}`}>
                    {done.includes(s.id) ? <Icon name="check" className="size-4" /> : i + 1}
                  </span>
                  {s.title}
                </button>
              </li>
            ))}
          </ol>
        </div>
      </aside>
    </div>
  )
}

export function AskView(props: Props) {
  const started = props.convo.messages.length > 0 || props.convo.pending
  return started ? <Chat {...props} /> : <Home {...props} />
}
