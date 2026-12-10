import type { HealthResponse } from '../api/types'
import { Icon } from './Icon'

export type HealthState =
  | { status: 'loading' }
  | { status: 'ok'; health: HealthResponse }
  | { status: 'down' }

export function StatusBanner({ state, onRetry }: { state: HealthState; onRetry: () => void }) {
  if (state.status === 'down') {
    return (
      <div role="alert" className="shrink-0 border-b border-red-200 bg-red-50 text-red-950 dark:border-red-900 dark:bg-red-950 dark:text-red-100">
        <div className="mx-auto flex max-w-6xl items-center gap-3 px-4 py-2 text-sm">
          <Icon name="alert" className="size-4 shrink-0" />
          <p className="flex-1">We can’t reach Verity right now. Check your internet connection.</p>
          <button type="button" onClick={onRetry} className="min-h-9 shrink-0 rounded-full border border-red-400 px-3 font-semibold hover:bg-red-100 dark:hover:bg-red-900">
            Try again
          </button>
        </div>
      </div>
    )
  }
  if (state.status === 'ok' && state.health.include_drafts) {
    return (
      <div role="status" className="shrink-0 border-b border-amber-200 bg-amber-50 text-amber-950 dark:border-amber-900 dark:bg-amber-950 dark:text-amber-100">
        <div className="mx-auto flex max-w-6xl items-center gap-2 px-4 py-1.5 text-xs sm:text-sm">
          <Icon name="alert" className="size-4 shrink-0" />
          <p><strong>Test mode.</strong> Verity is running on practice answers that are not real election information.</p>
        </div>
      </div>
    )
  }
  return null
}
