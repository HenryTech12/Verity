import type { Lang } from '../api/types'
import type { View } from '../lib/route'
import type { Theme } from '../lib/theme'
import { Icon, type IconName } from './Icon'
import { Logo } from './Logo'

const TABS: { view: View; label: string; short: string; icon: IconName }[] = [
  { view: 'ask', label: 'Ask', short: 'Ask', icon: 'message' },
  { view: 'guide', label: 'Voting guide', short: 'Guide', icon: 'vote' },
  { view: 'check', label: 'Check a message', short: 'Check', icon: 'shield' },
  { view: 'sources', label: 'Sources', short: 'Sources', icon: 'file' },
]

const LANG_LABELS: Record<string, string> = { en: 'English', pcm: 'Pidgin', yo: 'Yorùbá', ha: 'Hausa', ig: 'Igbo' }

interface TopProps {
  view: View
  languages: string[]
  lang: Lang | ''
  onLangChange: (l: Lang | '') => void
  theme: Theme
  onToggleTheme: () => void
}

export function TopBar({ view, languages, lang, onLangChange, theme, onToggleTheme }: TopProps) {
  return (
    <header className="shrink-0 border-b border-line bg-surface">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-3 px-4">
        <a href="#/ask" className="flex items-center gap-2.5" aria-label="Verity home">
          <Logo className="size-9" />
          <span className="font-display text-xl font-bold">Verity</span>
        </a>

        <nav aria-label="Main" className="ml-4 hidden gap-1 md:flex">
          {TABS.map((t) => (
            <a
              key={t.view}
              href={`#/${t.view}`}
              aria-current={view === t.view ? 'page' : undefined}
              className={`rounded-full px-3 py-2 text-[0.95rem] font-medium whitespace-nowrap transition-colors lg:px-4 ${
                view === t.view ? 'bg-tint text-ink' : 'text-muted hover:bg-soft hover:text-ink'
              }`}
            >
              {t.label}
            </a>
          ))}
        </nav>

        <div className="ml-auto flex items-center gap-2">
          <label className="flex h-10 items-center gap-1.5 rounded-full border border-line pr-1 pl-3 text-muted focus-within:border-ink">
            <Icon name="globe" className="size-4 shrink-0" />
            <span className="sr-only">Answer language</span>
            <select
              value={lang}
              onChange={(e) => onLangChange(e.target.value as Lang | '')}
              className="h-9 cursor-pointer rounded-full bg-surface pr-1 text-sm font-medium text-ink"
            >
              <option value="">Auto</option>
              {languages.filter((l) => l in LANG_LABELS).map((l) => (
                <option key={l} value={l}>{LANG_LABELS[l]}</option>
              ))}
            </select>
          </label>
          <button
            type="button"
            onClick={onToggleTheme}
            aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
            className="grid size-10 place-items-center rounded-full border border-line text-ink hover:bg-soft"
          >
            <Icon name={theme === 'dark' ? 'sun' : 'moon'} className="size-5" />
          </button>
        </div>
      </div>
    </header>
  )
}

/** Phone navigation, within thumb reach like any mobile app. */
export function BottomTabs({ view }: { view: View }) {
  return (
    <nav aria-label="Sections" className="shrink-0 border-t border-line bg-surface pb-[env(safe-area-inset-bottom)] md:hidden">
      <ul className="grid grid-cols-4">
        {TABS.map((t) => (
          <li key={t.view}>
            <a
              href={`#/${t.view}`}
              aria-current={view === t.view ? 'page' : undefined}
              className={`flex min-h-14 flex-col items-center justify-center gap-0.5 text-xs font-medium ${
                view === t.view ? 'text-ink' : 'text-muted'
              }`}
            >
              <span className={`grid h-7 w-12 place-items-center rounded-full ${view === t.view ? 'bg-tint' : ''}`}>
                <Icon name={t.icon} className="size-5" />
              </span>
              {t.short}
            </a>
          </li>
        ))}
      </ul>
    </nav>
  )
}
