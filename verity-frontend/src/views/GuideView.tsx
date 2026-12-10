import { Icon } from '../components/Icon'
import { QUESTIONS, STAGES } from '../data/content'

interface Props {
  done: string[]
  onToggle: (id: string) => void
  openId: string | null
  onOpen: (id: string | null) => void
  onAsk: (question: string) => void
  busy: boolean
}

export function GuideView({ done, onToggle, openId, onOpen, onAsk, busy }: Props) {
  const finished = STAGES.filter((s) => done.includes(s.id)).length

  /** Ticks this step and opens the next one still to do. */
  function complete(index: number) {
    const id = STAGES[index].id
    if (!done.includes(id)) onToggle(id)
    const rest = [...STAGES.slice(index + 1), ...STAGES.slice(0, index)]
    onOpen(rest.find((s) => !done.includes(s.id))?.id ?? null)
  }

  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-3xl px-4 py-6">
        <h1 className="text-3xl font-bold">Your voting guide</h1>
        <p className="mt-1 text-muted">Go step by step. Tap a question to get its answer, then tick the step off.</p>

        <div className="mt-4 flex items-center gap-3">
          <div
            role="progressbar"
            aria-label="Steps done"
            aria-valuemin={0}
            aria-valuemax={STAGES.length}
            aria-valuenow={finished}
            className="h-2 flex-1 overflow-hidden rounded-full bg-soft"
          >
            <div className="h-full rounded-full bg-brand transition-all" style={{ width: `${(finished / STAGES.length) * 100}%` }} />
          </div>
          <p className="text-sm font-semibold">{finished} of {STAGES.length} done</p>
        </div>

        {finished === STAGES.length && (
          <div className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-3xl bg-tint p-4">
            <p className="font-semibold">You’ve gone through every step.</p>
            <a href="#/ask" className="rounded-full bg-brand px-5 py-2.5 text-sm font-semibold text-brand-ink">Ask another question</a>
          </div>
        )}

        <ol className="mt-5 space-y-3">
          {STAGES.map((s, i) => {
            const open = openId === s.id
            const ticked = done.includes(s.id)
            return (
              <li key={s.id} className={`rounded-3xl border bg-surface ${open ? 'border-ink' : 'border-line'}`}>
                <h2>
                  <button
                    type="button"
                    aria-expanded={open}
                    onClick={() => onOpen(open ? null : s.id)}
                    className="flex w-full items-center gap-3 rounded-3xl p-4 text-left"
                  >
                    <span className={`grid size-10 shrink-0 place-items-center rounded-full font-bold ${ticked ? 'bg-brand text-brand-ink' : 'bg-tint'}`}>
                      {ticked ? <Icon name="check" /> : i + 1}
                    </span>
                    <span className="min-w-0 flex-1">
                      <span className="block text-lg font-bold">{s.title}</span>
                      <span className="block font-sans text-sm tracking-normal text-muted">{s.summary}</span>
                    </span>
                    {ticked && <span className="sr-only">Done</span>}
                    <Icon name="arrow" className={`size-4 shrink-0 text-muted transition-transform ${open ? 'rotate-90' : ''}`} />
                  </button>
                </h2>

                {open && (
                  <div className="animate-rise px-4 pb-4">
                    <ul className="divide-y divide-line border-y border-line">
                      {s.cards.map((id) => (
                        <li key={id}>
                          <button
                            type="button"
                            onClick={() => onAsk(QUESTIONS[id])}
                            disabled={busy}
                            className="flex min-h-12 w-full items-center gap-3 px-1 py-2 text-left font-medium hover:bg-canvas disabled:opacity-50"
                          >
                            <span className="flex-1">{QUESTIONS[id]}</span>
                            <Icon name="arrow" className="size-4 shrink-0 text-muted" />
                          </button>
                        </li>
                      ))}
                    </ul>
                    <div className="mt-4 flex flex-wrap gap-2">
                      <button
                        type="button"
                        onClick={() => complete(i)}
                        className="inline-flex min-h-11 items-center gap-2 rounded-full bg-brand px-5 text-sm font-semibold text-brand-ink hover:opacity-90"
                      >
                        <Icon name="check" className="size-4" />
                        {ticked ? 'Next step' : 'Done, next step'}
                      </button>
                      {ticked && (
                        <button type="button" onClick={() => onToggle(s.id)} className="min-h-11 rounded-full border border-line px-5 text-sm font-semibold hover:border-ink">
                          Mark as not done
                        </button>
                      )}
                    </div>
                  </div>
                )}
              </li>
            )
          })}
        </ol>
        <p className="mt-4 text-sm text-muted">Your ticks are saved on this device only.</p>
      </div>
    </div>
  )
}
