import { useCallback, useState } from 'react'

const KEY = 'verity-checklist'

function load(): string[] {
  try {
    const saved: unknown = JSON.parse(localStorage.getItem(KEY) ?? '[]')
    return Array.isArray(saved) ? saved.filter((x): x is string => typeof x === 'string') : []
  } catch {
    return []
  }
}

/** Which guide stages a person ticked off. Only stage names are kept, on their own device. */
export function useProgress() {
  const [done, setDone] = useState<string[]>(load)

  const toggle = useCallback((id: string) => {
    setDone((current) => {
      const next = current.includes(id) ? current.filter((x) => x !== id) : [...current, id]
      try {
        localStorage.setItem(KEY, JSON.stringify(next))
      } catch {
        /* storage blocked: the ticks last for this visit */
      }
      return next
    })
  }, [])

  return { done, toggle }
}
