import { useCallback, useEffect, useState } from 'react'
import { getHealth } from './api/client'
import type { Lang } from './api/types'
import { BottomTabs, TopBar } from './components/Nav'
import { StatusBanner, type HealthState } from './components/StatusBanner'
import { STAGES } from './data/content'
import { useConversation } from './hooks/useConversation'
import { useProgress } from './lib/progress'
import { useRoute } from './lib/route'
import { useTheme } from './lib/theme'
import { AskView } from './views/AskView'
import { CheckView } from './views/CheckView'
import { GuideView } from './views/GuideView'
import { SourcesView } from './views/SourcesView'

const DEFAULT_LANGUAGES = ['en', 'pcm']
const TITLES = { ask: 'Ask', guide: 'Voting guide', check: 'Check a message', sources: 'Sources' }

function App() {
  const { theme, toggle } = useTheme()
  const { view, go } = useRoute()
  const progress = useProgress()
  const asking = useConversation()
  const checking = useConversation()
  const [lang, setLang] = useState<Lang | ''>('')
  const [health, setHealth] = useState<HealthState>({ status: 'loading' })
  const [stageId, setStageId] = useState<string | null>(
    () => STAGES.find((s) => !progress.done.includes(s.id))?.id ?? null,
  )

  // Also wakes the backend up (the free host sleeps when idle) before the first question.
  const loadHealth = useCallback(() => {
    getHealth()
      .then((h) => setHealth({ status: 'ok', health: h }))
      .catch(() => setHealth({ status: 'down' }))
  }, [])

  const retryHealth = useCallback(() => {
    setHealth({ status: 'loading' })
    loadHealth()
  }, [loadHealth])

  useEffect(() => {
    loadHealth()
  }, [loadHealth])

  useEffect(() => {
    document.title = `${TITLES[view]} · Verity`
  }, [view])

  const languages = health.status === 'ok' && health.health.languages?.length ? health.health.languages : DEFAULT_LANGUAGES

  /** A question from anywhere in the app opens the conversation and sends it. */
  const ask = (question: string, language = lang) => {
    asking.send(question, language, false)
    go('ask')
  }

  // Our suggested questions are written in English, so say so: the server then never has to
  // stop and ask which language was meant.
  const askSuggested = (question: string) => ask(question, lang || 'en')

  const openStage = (id: string) => {
    setStageId(id)
    go('guide')
  }

  return (
    <div className="flex h-dvh flex-col overflow-hidden">
      <TopBar view={view} languages={languages} lang={lang} onLangChange={setLang} theme={theme} onToggleTheme={toggle} />
      <StatusBanner state={health} onRetry={retryHealth} />

      <main className="min-h-0 flex-1">
        {view === 'ask' && <AskView convo={asking} done={progress.done} onType={ask} onAsk={askSuggested} onOpenStage={openStage} />}
        {view === 'guide' && (
          <GuideView
            done={progress.done}
            onToggle={progress.toggle}
            openId={stageId}
            onOpen={setStageId}
            onAsk={askSuggested}
            busy={asking.busy}
          />
        )}
        {view === 'check' && <CheckView convo={checking} lang={lang} />}
        {view === 'sources' && <SourcesView />}
      </main>

      <BottomTabs view={view} />
    </div>
  )
}

export default App
