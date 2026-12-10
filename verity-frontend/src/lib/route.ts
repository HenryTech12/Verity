import { useCallback, useSyncExternalStore } from 'react'

export const VIEWS = ['ask', 'guide', 'check', 'sources'] as const
export type View = (typeof VIEWS)[number]

function read(): View {
  const name = window.location.hash.replace(/^#\/?/, '')
  return (VIEWS as readonly string[]).includes(name) ? (name as View) : 'ask'
}

function subscribe(onChange: () => void) {
  window.addEventListener('hashchange', onChange)
  return () => window.removeEventListener('hashchange', onChange)
}

/** Screens live in the address bar, so the phone's back button works. */
export function useRoute() {
  const view = useSyncExternalStore(subscribe, read)
  const go = useCallback((next: View) => {
    window.location.hash = `/${next}`
  }, [])
  return { view, go }
}
