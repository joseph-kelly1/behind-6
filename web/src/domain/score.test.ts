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
})
