import { describe, expect, it } from 'vitest'
import { cloneSample } from '../sample.ts'
import { courtSix, loopWindow, rallyForTime } from './proposals.ts'

describe('proposal helpers', () => {
  it('offers the six on court after a dated substitution', () => {
    const set = cloneSample().sets[0]!
    const starter = set.homeLineup[0]!
    const changed = { ...set, changes: [{ id: 'c1', rallyId: set.rallies[1]!.id, kind: 'substitution' as const, lineupVersion: 1 as const, team: 'home' as const, slot: 1, playerId: 'bench' }] }
    expect(courtSix(changed, set.rallies[0]!.id).home).toContain(starter)
    expect(courtSix(changed, set.rallies[1]!.id).home).toContain('bench')
    expect(courtSix(changed, set.rallies[1]!.id).home).not.toContain(starter)
  })

  it('finds no rally between cuts and keeps the loop inside the film', () => {
    const set = cloneSample().sets[0]!
    expect(rallyForTime(set, set.rallies[0]!.start)?.id).toBe(set.rallies[0]!.id)
    expect(rallyForTime(set, set.rallies[0]!.end + 0.5)).toBeNull()
    expect(loopWindow(0.5, 60)).toEqual({ start: 0, end: 1.5 })
    expect(loopWindow(59.5, 60).end).toBe(60)
  })
})
