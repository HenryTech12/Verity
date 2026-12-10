import type { HealthResponse, Lang, Reply } from './types'

const BASE = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/$/, '')
const TIMEOUT_MS = 75_000 // Render's free tier can take a minute to wake up.

export class ApiError extends Error {
  readonly code: string
  constructor(message: string, code: string) {
    super(message)
    this.code = code
  }
}

export function apiUrl(path: string): string {
  return `${BASE}${path}`
}

/** audio_url may be a relative path from the API; make it playable from here. */
export function resolveUrl(url: string): string {
  return /^https?:\/\//i.test(url) ? url : `${BASE}${url}`
}

async function request<T>(path: string, init: RequestInit): Promise<T> {
  const controller = new AbortController()
  const timer = setTimeout(() => controller.abort(), TIMEOUT_MS)
  try {
    const res = await fetch(`${BASE}${path}`, { ...init, signal: controller.signal })
    let data: unknown
    try {
      data = await res.json()
    } catch {
      throw new ApiError('Sorry, something went wrong. Please try again.', 'bad_response')
    }
    const err = (data as { error?: { code?: string; message?: string } }).error
    if (err) {
      throw new ApiError(err.message ?? 'Sorry, something went wrong.', err.code ?? 'error')
    }
    if (!res.ok) throw new ApiError('Sorry, something went wrong. Please try again.', `http_${res.status}`)
    return data as T
  } catch (e) {
    if (e instanceof ApiError) throw e
    if (e instanceof DOMException && e.name === 'AbortError') {
      throw new ApiError('The service is taking too long. Please try again in a moment.', 'timeout')
    }
    throw new ApiError(
      'Could not reach Verity. Check your internet connection and try again.',
      'network',
    )
  } finally {
    clearTimeout(timer)
  }
}

export function askText(text: string, lang: Lang | '', forwarded: boolean): Promise<Reply> {
  const body: Record<string, unknown> = { text, channel: 'web' }
  if (lang) body.lang = lang
  if (forwarded) body.forwarded = true
  return request<Reply>('/v1/ask', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}

export function askAudio(audio: Blob, filename: string): Promise<Reply> {
  const form = new FormData()
  form.append('file', audio, filename)
  form.append('channel', 'web')
  return request<Reply>('/v1/ask/audio', { method: 'POST', body: form })
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>('/v1/health', { method: 'GET' })
}
