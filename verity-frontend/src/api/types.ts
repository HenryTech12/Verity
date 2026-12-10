export type ReplyType =
  | 'answer'
  | 'rumour'
  | 'factcheck'
  | 'inec_statement'
  | 'cant_confirm'
  | 'not_our_area'
  | 'language_check'
  | 'info'
  | 'error'

export type Lang = 'en' | 'pcm' | 'yo' | 'ha' | 'ig'

export interface Source {
  title: string
  url: string
  section: string
}

export interface Reply {
  type: ReplyType
  card_id: string | null
  lang: string | null
  text: string
  source: Source | null
  audio_url: string | null
  score: number | null
  refused: boolean
  /** Only on voice questions. Shown to the user, never stored. */
  transcript?: string
}

export interface HealthResponse {
  status: string
  version: string
  cards_live: number
  languages: string[]
  include_drafts: boolean
}
