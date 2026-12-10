import { useState } from 'react'
import { resolveUrl } from '../api/client'
import type { Reply, ReplyType } from '../api/types'
import { answerAsText, answerBody, canShare, copyText, shareText } from '../lib/share'
import { Icon, type IconName } from './Icon'

interface Style {
  label: string
  icon: IconName
  badge: string
}

const OK = 'bg-tint text-ink'
const QUIET = 'bg-soft text-ink'
const CAUTION = 'bg-amber-100 text-amber-950 dark:bg-amber-900 dark:text-amber-50'

const STYLES: Record<ReplyType, Style> = {
  answer: { label: 'Official answer', icon: 'shield', badge: OK },
  rumour: { label: 'What INEC’s guidance says', icon: 'shield', badge: OK },
  factcheck: { label: 'Checked by a fact-checker', icon: 'file', badge: OK },
  inec_statement: { label: 'What INEC said', icon: 'shield', badge: OK },
  cant_confirm: { label: 'We can’t confirm that', icon: 'info', badge: CAUTION },
  not_our_area: { label: 'Outside what Verity covers', icon: 'info', badge: QUIET },
  language_check: { label: 'Which language?', icon: 'message', badge: QUIET },
  info: { label: 'Verity', icon: 'info', badge: QUIET },
  error: { label: 'Something went wrong', icon: 'alert', badge: 'bg-red-100 text-red-900 dark:bg-red-900 dark:text-red-100' },
}

function isHttp(url: string): boolean {
  return /^https?:\/\//i.test(url)
}

function ActionButton({ onClick, icon, children }: { onClick: () => void; icon: IconName; children: string }) {
  return (
    <button
      type="button"
      onClick={onClick}
      className="inline-flex min-h-10 items-center gap-2 rounded-full border border-line px-4 text-sm font-medium text-ink hover:bg-soft"
    >
      <Icon name={icon} className="size-4" />
      {children}
    </button>
  )
}

interface Props {
  reply: Reply
  onRetry?: () => void
}

export function AnswerCard({ reply, onRetry }: Props) {
  const [copied, setCopied] = useState(false)
  const style = STYLES[reply.type] ?? STYLES.info
  const source = reply.source
  const hasSource = !!source && (!!source.title || !!source.url)
  const isDevCard = reply.text.includes('TEST ANSWER for development only')
  const shareable = ['answer', 'rumour', 'factcheck', 'inec_statement'].includes(reply.type)

  async function onCopy() {
    if (await copyText(answerAsText(reply))) {
      setCopied(true)
      setTimeout(() => setCopied(false), 2000)
    }
  }

  return (
    <article className="animate-rise rounded-2xl rounded-tl-sm border border-line bg-surface p-4 shadow-sm sm:p-5" aria-label={style.label}>
      <p className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ${style.badge}`}>
        <Icon name={style.icon} className="size-3.5" />
        {style.label}
      </p>

      {reply.transcript && (
        <p className="mt-3 text-sm text-muted">
          We heard: <span className="italic">“{reply.transcript}”</span>
        </p>
      )}

      <p className="mt-3 text-[1.0625rem] leading-relaxed whitespace-pre-line break-words text-ink">
        {answerBody(reply)}
      </p>

      {hasSource && source && (
        <div className="mt-4 flex items-start gap-3 rounded-xl bg-canvas p-3 text-sm">
          <Icon name="file" className="mt-0.5 size-5 shrink-0 text-muted" />
          <div className="min-w-0">
            <p className="font-semibold text-ink">Where this comes from</p>
            <p className="break-words text-muted">
              {source.url && isHttp(source.url) ? (
                <a
                  href={source.url}
                  target="_blank"
                  rel="noopener noreferrer"
                  className="inline-flex items-center gap-1 font-medium text-ink underline underline-offset-2"
                >
                  {source.title || source.url}
                  <Icon name="external" className="size-3.5" />
                </a>
              ) : (
                source.title
              )}
              {source.section && source.section !== 'n/a' ? `, ${source.section}` : ''}
            </p>
          </div>
        </div>
      )}

      {reply.audio_url && (
        <div className="mt-4">
          <p className="mb-1 text-sm font-medium text-muted">Listen to this answer</p>
          <audio className="w-full" controls preload="none" src={resolveUrl(reply.audio_url)} aria-label="Listen to the answer" />
        </div>
      )}

      {isDevCard && (
        <p role="note" className="mt-4 rounded-lg bg-red-700 px-3 py-2 text-sm font-semibold text-white">
          Test card from development. This is not real election information.
        </p>
      )}

      {(shareable || onRetry) && (
        <div className="mt-4 flex flex-wrap gap-2">
          {onRetry && <ActionButton onClick={onRetry} icon="refresh">Try again</ActionButton>}
          {shareable && !isDevCard && (
            <>
              <ActionButton onClick={onCopy} icon={copied ? 'check' : 'copy'}>
                {copied ? 'Copied' : 'Copy'}
              </ActionButton>
              {canShare && (
                <ActionButton onClick={() => void shareText(answerAsText(reply))} icon="share">
                  Share
                </ActionButton>
              )}
            </>
          )}
        </div>
      )}
    </article>
  )
}
