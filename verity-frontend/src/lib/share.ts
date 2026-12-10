import type { Reply } from '../api/types'

/**
 * The backend also writes "Source: <title>, <section>." at the end of the text, for channels
 * that only show text. This page shows the source in its own box, so drop the repeat.
 */
export function answerBody(reply: Reply): string {
  const title = reply.source?.title
  if (!title) return reply.text
  for (const label of ['Source:', 'Orísun:']) {
    const at = reply.text.lastIndexOf(`${label} ${title}`)
    if (at > 0) return reply.text.slice(0, at).trimEnd()
  }
  return reply.text
}

/** Plain-text version of an answer, for copying or sharing. */
export function answerAsText(reply: Reply): string {
  const parts = [answerBody(reply)]
  const s = reply.source
  if (s && s.title) {
    const section = s.section && s.section !== 'n/a' ? `, ${s.section}` : ''
    parts.push(`Source: ${s.title}${section}`)
  }
  parts.push('Shared from Verity. Check official details at inecnigeria.org.')
  return parts.join('\n\n')
}

export async function copyText(text: string): Promise<boolean> {
  try {
    await navigator.clipboard.writeText(text)
    return true
  } catch {
    return false
  }
}

export const canShare = typeof navigator !== 'undefined' && typeof navigator.share === 'function'

export async function shareText(text: string): Promise<void> {
  try {
    await navigator.share({ text })
  } catch {
    /* the person closed the share sheet */
  }
}
