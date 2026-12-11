import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import App from '../App'
import type { Reply } from '../api/types'

const answer: Reply = {
  type: 'answer',
  card_id: 'C-105',
  lang: 'en',
  text: 'Sample reply text from the server.',
  source: { title: 'Sample Document', url: 'https://example.org/doc.pdf', section: 's.1' },
  audio_url: null,
  score: 0.9,
  refused: false,
}

const health = { status: 'ok', version: '0.1.0', cards_live: 1, languages: ['en', 'pcm'], include_drafts: false }

function json(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } })
}

/** Fakes the backend and records every question sent to it. */
function fakeBackend(ask: () => Response | Promise<Response>) {
  const sent: Record<string, unknown>[] = []
  vi.stubGlobal('fetch', vi.fn(async (url: string, init?: RequestInit) => {
    if (url.endsWith('/v1/health')) return json(health)
    sent.push(JSON.parse(String(init?.body)))
    return ask()
  }))
  return sent
}

beforeEach(() => {
  window.location.hash = ''
  localStorage.clear()
})

describe('asking a question', () => {
  it('shows the reply with its source', async () => {
    const sent = fakeBackend(() => json(answer))
    const user = userEvent.setup()
    render(<App />)

    await user.type(screen.getByLabelText('Your question'), 'Can I vote without a PVC?{Enter}')

    expect(await screen.findByText(answer.text)).toBeInTheDocument()
    expect(screen.getByRole('link', { name: /Sample Document/ })).toHaveAttribute('href', answer.source!.url)
    expect(sent).toEqual([{ text: 'Can I vote without a PVC?', channel: 'web' }])
  })

  it('shows the source once, even though the text repeats it', async () => {
    fakeBackend(() => json({ ...answer, text: `${answer.text} Source: Sample Document, s.1.` }))
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getByRole('button', { name: 'Can I vote without a PVC?' }))

    expect(await screen.findByText(answer.text)).toBeInTheDocument()
    expect(screen.queryByText(/Source: Sample Document/)).not.toBeInTheDocument()
  })

  it('sends forwarded: true when checking a message', async () => {
    const sent = fakeBackend(() => json({ ...answer, type: 'rumour' }))
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getAllByRole('link', { name: 'Check a message' })[0])
    await user.type(await screen.findByLabelText('Paste the message you received'), 'Some forwarded text')
    await user.click(screen.getByRole('button', { name: 'Check this message' }))

    expect(await screen.findByText('What INEC’s guidance says')).toBeInTheDocument()
    expect(sent[0]).toMatchObject({ forwarded: true })
  })

  it.each([
    ['factcheck', 'Checked by a fact-checker'],
    ['inec_statement', 'What INEC said'],
  ] as const)('labels a %s reply', async (type, label) => {
    fakeBackend(() => json({ ...answer, type }))
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getByRole('button', { name: 'Can I vote without a PVC?' }))

    expect(await screen.findByText(label)).toBeInTheDocument()
  })

  it('shows the server message on error and can try again', async () => {
    let calls = 0
    fakeBackend(() => (++calls === 1 ? json({ error: { code: 'x', message: 'Please try later.' } }, 500) : json(answer)))
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getByRole('button', { name: 'Can I vote without a PVC?' }))
    expect(await screen.findByText('Please try later.')).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Try again' }))
    expect(await screen.findByText(answer.text)).toBeInTheDocument()
    expect(screen.queryByText('Please try later.')).not.toBeInTheDocument()
  })

  it('warns clearly about development test cards', async () => {
    fakeBackend(() => json({ ...answer, text: 'TEST ANSWER for development only.' }))
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getByRole('button', { name: 'Can I vote without a PVC?' }))

    expect(await screen.findByRole('note')).toHaveTextContent('not real election information')
    expect(screen.queryByRole('button', { name: 'Copy' })).not.toBeInTheDocument()
  })
})

describe('moving through the app', () => {
  it('suggests what to ask next after an answer', async () => {
    const sent = fakeBackend(() => json(answer))
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getByRole('button', { name: 'Can I vote without a PVC?' }))
    await user.click(await screen.findByRole('button', { name: 'What if my PVC is lost or damaged?' }))

    expect(sent.map((s) => s.text)).toEqual(['Can I vote without a PVC?', 'What if my PVC is lost or damaged?'])
  })

  it('ticks off guide steps and sends guide questions to the conversation', async () => {
    const sent = fakeBackend(() => json(answer))
    const user = userEvent.setup()
    render(<App />)

    await user.click(screen.getAllByRole('link', { name: 'Voting guide' })[0])
    await user.click(await screen.findByRole('button', { name: 'Done, next step' }))
    expect(screen.getByRole('progressbar')).toHaveAttribute('aria-valuenow', '1')
    expect(JSON.parse(localStorage.getItem('verity-checklist')!)).toEqual(['register'])

    await user.click(screen.getByRole('button', { name: 'Can I vote without a PVC?' }))
    expect(await screen.findByText(answer.text)).toBeInTheDocument()
    expect(sent).toEqual([{ text: 'Can I vote without a PVC?', lang: 'en', channel: 'web' }])
  })
})
