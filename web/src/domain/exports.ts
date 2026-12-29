import type { RallyMatch } from './filters.ts'

export type ClipMode = 'rally' | 'contact'
export type ClipSource = { rallyId: string; contactId?: string }

export const DEFAULT_PADDING: Record<ClipMode, { before: number; after: number }> = {
  rally: { before: 2, after: 1 },
  contact: { before: 1, after: 1 },
}
export const MAX_PADDING = 10

/** The rallies or contacts a reel is cut from, in the order the filter found them. */
export function clipSources(matches: RallyMatch[], mode: ClipMode): ClipSource[] {
  if (mode === 'rally') {
    return [...new Set(matches.map((match) => match.rally.id))].map((rallyId) => ({ rallyId }))
  }
  return matches.flatMap((match) =>
    match.contacts.map((contact) => ({ rallyId: match.rally.id, contactId: contact.id })),
  )
}

/** Return why these settings cannot make a reel, or null. */
export function paddingProblem(mode: ClipMode, before: string, after: string): string | null {
  const values = [before, after].map((text) => (text.trim() === '' ? NaN : Number(text)))
  if (values.some((value) => !(value >= 0 && value <= MAX_PADDING))) {
    return `Seconds before and after must be from 0 to ${MAX_PADDING}.`
  }
  if (mode === 'contact' && values[0]! + values[1]! < 0.5) {
    return 'A contact clip needs at least 0.5 seconds.'
  }
  return null
}

export function countLabel(count: number, mode: ClipMode): string {
  if (mode === 'rally') return `${count} ${count === 1 ? 'rally' : 'rallies'}`
  return `${count} ${count === 1 ? 'contact' : 'contacts'}`
}
