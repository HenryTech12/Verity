import { Logo } from './Logo'

export function Typing({ slow }: { slow: boolean }) {
  return (
    <div className="flex items-start gap-3" role="status" aria-live="polite">
      <Logo className="size-8 shrink-0" />
      <div className="rounded-2xl rounded-tl-sm border border-line bg-surface px-4 py-3">
        <span className="sr-only">Looking for the official answer</span>
        <span className="flex gap-1 py-1" aria-hidden="true">
          {[0, 1, 2].map((i) => (
            <span key={i} className="size-2 rounded-full bg-brand animate-dot" style={{ animationDelay: `${i * 0.18}s` }} />
          ))}
        </span>
        {slow && <p className="mt-2 text-sm text-muted">Verity is waking up. The first answer can take up to a minute.</p>}
      </div>
    </div>
  )
}
