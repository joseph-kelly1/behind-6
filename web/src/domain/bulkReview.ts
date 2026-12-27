import type { MatchSet, Rally, Winner } from '../schema.ts'
import { scoreSet } from './score.ts'

export type ReviewFilter = 'all' | 'needs-review' | 'disputed'

export type SkipReason = {
  rallyId: string
  reason: string
}

export type BatchResult = {
  set: MatchSet
  changed: string[]
  skipped: SkipReason[]
}

const EXPLICIT_WINNERS = new Set(['home', 'away', 'replay'])

export function hasExplicitWinner(rally: Rally): boolean {
  return rally.winner !== null && EXPLICIT_WINNERS.has(rally.winner)
}

export function rallyDisputed(rally: Rally): boolean {
  if ((rally as Rally & { disputed?: boolean | null }).disputed === true) {
    return true
  }
  return rally.contacts.some((contact) => contact.disputed === true)
}

export function rallyNeedsReview(rally: Rally): boolean {
  return !rally.confirmed || !hasExplicitWinner(rally) || rallyDisputed(rally)
}

export function visibleRallies(set: MatchSet, filter: ReviewFilter): Rally[] {
  if (filter === 'needs-review') {
    return set.rallies.filter(rallyNeedsReview)
  }
  if (filter === 'disputed') {
    return set.rallies.filter(rallyDisputed)
  }
  return set.rallies
}

function selectedRallies(set: MatchSet, ids: string[]): { found: Rally[]; skipped: SkipReason[] } {
  const wanted = [...new Set(ids)]
  const found: Rally[] = []
  const skipped: SkipReason[] = []
  if (wanted.length === 0) {
    skipped.push({ rallyId: '', reason: 'Select at least one rally.' })
    return { found, skipped }
  }
  for (const id of wanted) {
    const rally = set.rallies.find((item) => item.id === id)
    if (!rally) {
      skipped.push({ rallyId: id, reason: 'That rally is not in this set.' })
      continue
    }
    found.push(rally)
  }
  return { found, skipped }
}

function applyRallyPatches(set: MatchSet, patches: Map<string, Partial<Rally>>): MatchSet {
  if (patches.size === 0) {
    return set
  }
  return {
    ...set,
    complete: false,
    rallies: set.rallies.map((rally) => {
      const patch = patches.get(rally.id)
      return patch ? { ...rally, ...patch, id: rally.id } : rally
    }),
  }
}

export function confirmSelected(set: MatchSet, ids: string[]): BatchResult {
  const { found, skipped } = selectedRallies(set, ids)
  const patches = new Map<string, Partial<Rally>>()
  const changed: string[] = []
  for (const rally of found) {
    if (!hasExplicitWinner(rally)) {
      skipped.push({ rallyId: rally.id, reason: 'Confirm needs an explicit winner.' })
      continue
    }
    if (rally.confirmed) {
      skipped.push({ rallyId: rally.id, reason: 'Already confirmed.' })
      continue
    }
    patches.set(rally.id, { confirmed: true })
    changed.push(rally.id)
  }
  return { set: applyRallyPatches(set, patches), changed, skipped }
}

export function unconfirmSelected(set: MatchSet, ids: string[]): BatchResult {
  const { found, skipped } = selectedRallies(set, ids)
  const patches = new Map<string, Partial<Rally>>()
  const changed: string[] = []
  for (const rally of found) {
    if (!rally.confirmed) {
      skipped.push({ rallyId: rally.id, reason: 'Already unconfirmed.' })
      continue
    }
    patches.set(rally.id, { confirmed: false })
    changed.push(rally.id)
  }
  return { set: applyRallyPatches(set, patches), changed, skipped }
}

export function correctSelected(set: MatchSet, ids: string[], winner: Winner): BatchResult {
  const { found, skipped } = selectedRallies(set, ids)
  const patches = new Map<string, Partial<Rally>>()
  const changed: string[] = []
  if (winner === null || !EXPLICIT_WINNERS.has(winner)) {
    for (const rally of found) {
      skipped.push({ rallyId: rally.id, reason: 'Choose an explicit winner before correcting selected rallies.' })
    }
    return { set, changed, skipped }
  }
  for (const rally of found) {
    if (rally.winner === winner && !rally.confirmed) {
      skipped.push({ rallyId: rally.id, reason: 'Winner already matches and the rally is unconfirmed.' })
      continue
    }
    patches.set(rally.id, { winner, confirmed: false })
    changed.push(rally.id)
  }
  return { set: applyRallyPatches(set, patches), changed, skipped }
}

export function scoreAfterBatch(set: MatchSet): ReturnType<typeof scoreSet> {
  return scoreSet(set)
}
