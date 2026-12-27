import { describe, expect, it } from 'vitest'
import { cloneSample } from '../sample.ts'
import { matchStats } from './matchStats.ts'
import {
  confirmSelected,
  correctSelected,
  rallyDisputed,
  rallyNeedsReview,
  unconfirmSelected,
  visibleRallies,
} from './bulkReview.ts'
import { scoreSet } from './score.ts'
import type { MatchSet } from '../schema.ts'

function sampleSet(): MatchSet {
  const set = cloneSample().sets[0]
  if (!set) {
    throw new Error('missing sample set')
  }
  return structuredClone(set)
}

describe('bulk review', () => {
  it('lists needs review and disputed rallies without hiding the default set', () => {
    const set = sampleSet()
    const first = set.rallies[0]
    const second = set.rallies[1]
    if (!first || !second) {
      throw new Error('missing rallies')
    }
    first.confirmed = false
    first.winner = null
    const dig = second.contacts.find((contact) => contact.skill === 'serve') ?? second.contacts[0]
    if (!dig) {
      throw new Error('missing contact')
    }
    dig.disputed = true

    expect(visibleRallies(set, 'all')).toHaveLength(set.rallies.length)
    expect(visibleRallies(set, 'needs-review').map((rally) => rally.id)).toEqual(expect.arrayContaining([first.id, second.id]))
    expect(visibleRallies(set, 'disputed').map((rally) => rally.id)).toEqual([second.id])
    expect(rallyNeedsReview(first)).toBe(true)
    expect(rallyDisputed(second)).toBe(true)
    expect(rallyNeedsReview(set.rallies[2]!)).toBe(false)
  })

  it('confirms only selected rallies that already have an explicit winner', () => {
    const set = sampleSet()
    const ready = set.rallies[0]
    const open = set.rallies[1]
    const missing = set.rallies[2]
    if (!ready || !open || !missing) {
      throw new Error('missing rallies')
    }
    ready.confirmed = false
    open.confirmed = false
    open.winner = null
    missing.confirmed = false

    const result = confirmSelected(set, [ready.id, open.id, 'missing-rally'])
    expect(result.changed).toEqual([ready.id])
    expect(result.set.rallies.find((rally) => rally.id === ready.id)?.confirmed).toBe(true)
    expect(result.set.rallies.find((rally) => rally.id === open.id)?.confirmed).toBe(false)
    expect(result.set.rallies.find((rally) => rally.id === missing.id)?.confirmed).toBe(false)
    expect(result.skipped.map((item) => item.reason)).toEqual(
      expect.arrayContaining(['Confirm needs an explicit winner.', 'That rally is not in this set.']),
    )
  })

  it('unconfirms selected records and leaves score off those rallies', () => {
    const set = sampleSet()
    const before = scoreSet(set)
    const first = set.rallies[0]
    if (!first) {
      throw new Error('missing rally')
    }
    const result = unconfirmSelected(set, [first.id])
    expect(result.changed).toEqual([first.id])
    expect(result.set.rallies[0]?.confirmed).toBe(false)
    const after = scoreSet(result.set)
    expect(after.homeScore + after.awayScore).toBe(before.homeScore + before.awayScore - 1)
    expect(after.rows[1]).toMatchObject({ homeScore: 0, awayScore: 0 })
  })

  it('corrects selected winners, unconfirms them and reports skipped empty selection', () => {
    const set = sampleSet()
    const first = set.rallies[0]
    const second = set.rallies[1]
    if (!first || !second) {
      throw new Error('missing rallies')
    }
    const empty = correctSelected(set, [], 'away')
    expect(empty.changed).toEqual([])
    expect(empty.skipped[0]?.reason).toBe('Select at least one rally.')

    const result = correctSelected(set, [first.id, second.id], 'away')
    expect(result.changed).toEqual([first.id, second.id])
    expect(result.set.rallies[0]).toMatchObject({ winner: 'away', confirmed: false })
    expect(result.set.rallies[1]).toMatchObject({ winner: 'away', confirmed: false })
    const scored = scoreSet(result.set)
    expect(scored.homeScore + scored.awayScore).toBe(scoreSet(set).homeScore + scoreSet(set).awayScore - 2)
  })

  it('recalculates rotation stats after a batch confirm', () => {
    const project = cloneSample()
    const set = project.sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    for (const rally of set.rallies) {
      rally.confirmed = false
    }
    const before = matchStats(project, { setId: set.id, rotationTeam: 'home' })
    expect(before.teams.find((row) => row.team === 'home')?.pointsScored ?? 0).toBe(0)

    const confirmed = confirmSelected(
      set,
      set.rallies.map((rally) => rally.id),
    )
    expect(confirmed.skipped).toEqual([])
    project.sets[0] = confirmed.set
    const after = matchStats(project, { setId: set.id, rotationTeam: 'away', rotation: 1 })
    expect(after.rotationTeam).toBe('away')
    expect((after.teams.find((row) => row.team === 'home')?.pointsScored ?? 0) + (after.teams.find((row) => row.team === 'away')?.pointsScored ?? 0)).toBeGreaterThan(0)
    expect(scoreSet(confirmed.set).homeScore + scoreSet(confirmed.set).awayScore).toBe(10)
  })
})
