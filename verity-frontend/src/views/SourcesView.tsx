import type { ReactNode } from 'react'
import { apiUrl } from '../api/client'
import { Icon, type IconName } from '../components/Icon'
import { INEC_SITE, REPO_URL, SOURCES } from '../data/content'

const CHANNELS = [
  { label: 'WhatsApp', url: import.meta.env.VITE_WHATSAPP_URL },
  { label: 'Call', url: import.meta.env.VITE_PHONE_NUMBER && `tel:${import.meta.env.VITE_PHONE_NUMBER}` },
  { label: 'Instagram', url: import.meta.env.VITE_INSTAGRAM_URL },
].filter((c): c is { label: string; url: string } => !!c.url)

const LIMITS = [
  'Verity doesn’t write answers. Every reply is a pre-written answer card that people checked against INEC documents.',
  'It never talks about candidates or parties, and never says who to vote for.',
  'It doesn’t judge messages or people. For a forwarded message, it shows what INEC’s documents say.',
  'If it can’t find a checked answer, it says so and points you to INEC.',
  'It never connects to INEC’s live systems, such as voter verification or result portals.',
  'This is a prototype and is not approved for use in real elections. For anything official, check with INEC directly.',
]

const LINK = 'font-semibold text-ink underline underline-offset-2'

function Block({ icon, title, children }: { icon: IconName; title: string; children: ReactNode }) {
  return (
    <section className="rounded-3xl border border-line bg-surface p-5">
      <h2 className="flex items-center gap-3 text-lg font-bold">
        <span className="grid size-9 shrink-0 place-items-center rounded-xl bg-tint">
          <Icon name={icon} />
        </span>
        {title}
      </h2>
      <div className="mt-3 space-y-3 text-[0.95rem] leading-relaxed text-muted">{children}</div>
    </section>
  )
}

export function SourcesView() {
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto max-w-3xl space-y-4 px-4 py-6">
        <div>
          <h1 className="text-3xl font-bold">Where answers come from</h1>
          <p className="mt-1 text-muted">Open the documents and read them yourself.</p>
        </div>

        <ul className="space-y-3">
          {SOURCES.map((s) => (
            <li key={s.url}>
              <a href={s.url} target="_blank" rel="noopener noreferrer" className="flex items-start gap-4 rounded-3xl bg-forest p-5 text-white hover:bg-forest-deep">
                <Icon name="file" className="mt-1 size-6 shrink-0 text-lime" />
                <span className="min-w-0 flex-1">
                  <span className="block font-display text-lg font-bold">{s.title}</span>
                  <span className="mt-1 block text-sm text-white/80">{s.about}</span>
                </span>
                <Icon name="external" className="mt-1 size-5 shrink-0" />
              </a>
            </li>
          ))}
        </ul>

        <Block icon="shield" title="What Verity does and doesn’t do">
          <ul className="space-y-2">
            {LIMITS.map((l) => (
              <li key={l} className="flex gap-2.5">
                <Icon name="check" className="mt-1 size-4 shrink-0 text-ink" />
                {l}
              </li>
            ))}
          </ul>
        </Block>

        <Block icon="lock" title="Your privacy">
          <p>
            Verity doesn’t save the text of your questions, voice recordings, phone numbers or usernames. It keeps only a
            basic usage log: time, channel, language, which answer was used, and whether it had to decline.
          </p>
          <p>
            This page keeps your conversation in memory only. It disappears when you close or refresh the page. Only your
            light or dark choice and the steps you ticked in the guide are remembered, on this device.
          </p>
          <p>
            To understand a question, Verity may send it to outside services: a language service that only sorts questions
            into categories, and a speech service for voice questions. The service that hosts Verity also keeps standard
            server logs, which include your network address. Please don’t type personal details.
          </p>
          <p><a href={apiUrl('/privacy')} className={LINK}>Read the full privacy notice</a></p>
        </Block>

        {CHANNELS.length > 0 && (
          <Block icon="message" title="Other ways to ask">
            <ul className="flex flex-wrap gap-2">
              {CHANNELS.map((c) => (
                <li key={c.label}>
                  <a href={c.url} target="_blank" rel="noopener noreferrer" className="inline-flex min-h-11 items-center rounded-full border border-line px-5 font-semibold text-ink hover:border-ink">
                    {c.label}
                  </a>
                </li>
              ))}
            </ul>
          </Block>
        )}

        <p className="flex flex-wrap gap-x-5 gap-y-2 py-2 text-sm">
          <a href={INEC_SITE} target="_blank" rel="noopener noreferrer" className={LINK}>INEC website</a>
          <a href={REPO_URL} target="_blank" rel="noopener noreferrer" className={LINK}>Source code</a>
        </p>
      </div>
    </div>
  )
}
