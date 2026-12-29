import { describe, expect, it } from 'vitest'
import { cloneSample } from '../sample.ts'
import { scoreSet } from './score.ts'
import type { MatchSet } from '../schema.ts'

function tinySet(winners: Array<MatchSet['rallies'][number]['winner']>): MatchSet {
  const sample = cloneSample().sets[0]
  if (!sample) {
    throw new Error('missing sample set')
  }
  return {
    ...sample,
    firstServer: 'home',
    homeRotation: 1,
    awayRotation: 1,
    rallies: winners.map((winner, index) => ({
      id: `r${index + 1}`,
      start: index,
      end: index + 0.5,
      winner,
      confirmed: true,
      contacts: [],
    })),
  }
}

describe('score and rotation', () => {
  it('rotates the receiving team once after a side out', () => {
    const scored = scoreSet(tinySet(['away']))
    expect(scored.homeScore).toBe(0)
    expect(scored.awayScore).toBe(1)
    expect(scored.server).toBe('away')
    expect(scored.awayRotation).toBe(2)
    expect(scored.homeRotation).toBe(1)
  })

  it('keeps serve order and rotation when the serving team holds', () => {
    const scored = scoreSet(tinySet(['home', 'home']))
    expect(scored.homeScore).toBe(2)
    expect(scored.server).toBe('home')
    expect(scored.homeRotation).toBe(1)
  })

  it('leaves score and serve order unchanged after a replay', () => {
    const scored = scoreSet(tinySet(['home', 'replay', 'home']))
    expect(scored.rows[1]).toMatchObject({ homeScore: 1, awayScore: 0, server: 'home', homeRotation: 1 })
    expect(scored.rows[2]).toMatchObject({ homeScore: 1, awayScore: 0, server: 'home', homeRotation: 1 })
    expect(scored.homeScore).toBe(2)
  })

  it('does not move the score or rotation for an unconfirmed winner', () => {
    const set = tinySet(['home', 'home'])
    const first = set.rallies[0]
    if (!first) {
      throw new Error('missing rally')
    }
    first.confirmed = false
    const scored = scoreSet(set)
    expect(scored.rows[1]).toMatchObject({ homeScore: 0, awayScore: 0, server: 'home', homeRotation: 1 })
    expect(scored.homeScore).toBe(1)
  })

  it('records the score before each sample rally', () => {
    const set = cloneSample().sets[0]
    if (!set) {
      throw new Error('missing sample set')
    }
    const scored = scoreSet(set)
    expect(scored.rows[0]).toMatchObject({ homeScore: 0, awayScore: 0, server: 'home', homeRotation: 1 })
    expect(scored.homeScore + scored.awayScore).toBe(10)
  })

  it('keeps a 12 to 12 side out on the receiving rotation before the point', () => {
    const winners: Array<MatchSet['rallies'][number]['winner']> = []
    for (let i = 0; i < 12; i += 1) {
      winners.push('home', 'away')
    }
    const set = tinySet([...winners, 'home'])
    set.firstServer = 'away'
    set.homeRotation = 4
    const scored = scoreSet(set)
    const last = scored.rows.at(-1)
    expect(last).toMatchObject({ homeScore: 12, awayScore: 12, server: 'away', homeRotation: 4 })
    expect(scored.homeScore).toBe(13)
    expect(scored.awayScore).toBe(12)
    expect(scored.homeRotation).toBe(5)
  })

  it('does not apply substitution or libero changes to occupants or rotation', () => {
    const set = tinySet(['home'])
    set.changes = [
      { id: 'sub-1', rallyId: 'r1', kind: 'substitution', team: 'home', slot: 1, playerId: 'h7' },
      { id: 'lib-1', rallyId: 'r1', kind: 'libero', team: 'home', slot: 5, playerId: 'h7' },
    ]
    const scored = scoreSet(set)
    expect(scored.rows[0]?.homeLineup[0]).toBe(set.homeLineup[0])
    expect(scored.rows[0]?.homeRotation).toBe(1)
    expect(scored.homeScore).toBe(1)
  })

  it('applies opted-in dated lineup changes before the named rally without rotating', () => {
    const set = tinySet(['home', 'away'])
    set.changes = [
      { id: 'sub-1', rallyId: 'r2', kind: 'substitution', team: 'home', slot: 1, playerId: 'h7', lineupVersion: 1 },
      { id: 'lib-1', rallyId: 'r2', kind: 'libero', team: 'away', slot: 5, playerId: 'a7', lineupVersion: 1 },
      { id: 'return-1', rallyId: 'r2', kind: 'return', team: 'home', slot: 1, playerId: 'h7', lineupVersion: 1 },
    ]
    const scored = scoreSet(set)
    expect(scored.rows[0]?.homeLineup[0]).toBe(set.homeLineup[0])
    expect(scored.rows[1]?.homeLineup[0]).toBe(set.homeLineup[0])
    expect(scored.rows[1]?.awayLineup[4]).toBe('a7')
    expect(scored.rows[1]?.homeRotation).toBe(1)
    expect(set.homeLineup[0]).not.toBe('h7')
    expect(scored.rows[0]?.homeLineup[0]).toBe(set.homeLineup[0])
  })

  it('returns a libero to the displaced player and rejects mismatched or simultaneous liberos', () => {
    const set = tinySet(['home', 'home'])
    set.changes = [
      { id: 'lib-1', rallyId: 'r1', kind: 'libero', team: 'home', slot: 5, playerId: 'h7', lineupVersion: 1 },
      { id: 'return-1', rallyId: 'r2', kind: 'return', team: 'home', slot: 5, playerId: 'h7', lineupVersion: 1 },
    ]
    const scored = scoreSet(set)
    expect(scored.rows[0]?.homeLineup[4]).toBe('h7')
    expect(scored.rows[1]?.homeLineup[4]).toBe(set.homeLineup[4])
    expect(scored.conflicts).toEqual([])
    set.changes = [
      { id: 'lib-1', rallyId: 'r1', kind: 'libero', team: 'home', slot: 5, playerId: 'h7', lineupVersion: 1 },
      { id: 'lib-2', rallyId: 'r2', kind: 'libero', team: 'home', slot: 6, playerId: 'h8', lineupVersion: 1 },
    ]
    expect(scoreSet(set).conflicts.join(' ')).toMatch(/two liberos/)
  })

  it('lets a libero replace a substitute, then returns to the substitute and starter', () => {
    const set = tinySet(['home', 'home', 'home', 'home'])
    set.changes = [
      { id: 'sub-1', rallyId: 'r1', kind: 'substitution', team: 'home', slot: 1, playerId: 'h7', lineupVersion: 1 },
      { id: 'lib-1', rallyId: 'r2', kind: 'libero', team: 'home', slot: 1, playerId: 'h8', lineupVersion: 1 },
      { id: 'return-lib', rallyId: 'r3', kind: 'return', team: 'home', slot: 1, playerId: 'h8', lineupVersion: 1 },
      { id: 'return-sub', rallyId: 'r4', kind: 'return', team: 'home', slot: 1, playerId: 'h7', lineupVersion: 1 },
    ]
    const scored = scoreSet(set)
    expect(scored.rows.map((row) => row.homeLineup[0])).toEqual(['h7', 'h8', 'h7', set.homeLineup[0]])
    expect(scored.conflicts).toEqual([])
  })

  it('flags a duplicate active player and leaves the lineup intact', () => {
    const set = tinySet(['home'])
    set.changes = [{ id: 'bad', rallyId: 'r1', kind: 'substitution', team: 'home', slot: 2, playerId: set.homeLineup[0], lineupVersion: 1 }]
    const scored = scoreSet(set)
    expect(scored.rows[0]?.homeLineup).toEqual(set.homeLineup)
    expect(scored.conflicts.join(' ')).toMatch(/two slots/)
  })

  it('toggles near on a switch and flags a checkpoint mismatch', () => {
    const set = tinySet(['home', 'home'])
    set.changes = [
      { id: 'sw-1', rallyId: 'r2', kind: 'switch' },
      { id: 'cp-1', rallyId: 'r2', kind: 'checkpoint', homeScore: 4, awayScore: 0 },
    ]
    const scored = scoreSet(set)
    expect(scored.rows[0]?.near).toBe('home')
    expect(scored.rows[1]?.near).toBe('away')
    expect(scored.conflicts[0]).toMatch(/Checkpoint before rally r2/)
    expect(scored.rows[1]).toMatchObject({ homeScore: 4, awayScore: 0 })
  })
})
