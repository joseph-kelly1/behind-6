import { describe, expect, it } from 'vitest'
import { courtToSvg, resolvedEnd, toDisplayPoint } from './court.ts'
import { pathsNearPoint, type HitPath } from './courtHit.ts'
import type { MatchSet } from '../schema.ts'

function hitPath(set: MatchSet, contactId: string): HitPath {
  const rally = set.rallies.find((item) => item.contacts.some((contact) => contact.id === contactId))
  const contact = rally?.contacts.find((item) => item.id === contactId)
  if (!rally || !contact?.origin) {
    throw new Error(`missing path ${contactId}`)
  }
  const end = resolvedEnd(contact, rally.contacts)
  return {
    rallyId: rally.id,
    contactId,
    start: courtToSvg(toDisplayPoint(contact.origin, set.near, 'team')),
    end: end ? courtToSvg(toDisplayPoint(end, set.near, 'team')) : null,
  }
}

describe('court pointer hits', () => {
  it('finds both overlapping sample attacks near the rally 2 path', () => {
    const set: MatchSet = {
      id: 'set-1',
      name: 'Set 1',
      videoId: null,
      duration: 60,
      fps: 30,
      near: 'home',
      firstServer: 'home',
      homeLineup: [],
      awayLineup: [],
      homeRotation: 1,
      awayRotation: 1,
      complete: false,
      rallies: [
        {
          id: 'r2',
          start: 8,
          end: 11.4,
          winner: 'home',
          confirmed: true,
          contacts: [
            {
              id: 'c8',
              time: 10.4,
              team: 'away',
              playerId: 'a1',
              skill: 'attack',
              outcome: 'play',
              grade: '',
              phase: '',
              origin: { x: 2.2, y: 10.4 },
              end: { x: 2.0, y: 8.6 },
              nextId: 'c9',
            },
            {
              id: 'c9',
              time: 10.8,
              team: 'home',
              playerId: 'h4',
              skill: 'block',
              outcome: 'kill',
              grade: '',
              phase: '',
              origin: { x: 2.0, y: 8.6 },
              end: { x: 2.4, y: 10.8 },
              nextId: null,
            },
          ],
        },
        {
          id: 'r9',
          start: 50,
          end: 53.4,
          winner: 'home',
          confirmed: true,
          contacts: [
            {
              id: 'c31',
              time: 51.5,
              team: 'away',
              playerId: 'a1',
              skill: 'attack',
              outcome: 'play',
              grade: '',
              phase: '',
              origin: { x: 1.8, y: 10.6 },
              end: { x: 2.5, y: 5.0 },
              nextId: 'c32',
            },
            {
              id: 'c32',
              time: 51.95,
              team: 'home',
              playerId: 'h7',
              skill: 'dig',
              outcome: 'dig',
              grade: '',
              phase: '',
              origin: { x: 2.5, y: 5.0 },
              end: { x: 4.6, y: 6.4 },
              nextId: null,
            },
          ],
        },
      ],
    }

    const c8 = hitPath(set, 'c8')
    const c31 = hitPath(set, 'c31')
    const point = {
      x: (c8.start.x + (c8.end?.x ?? c8.start.x)) / 2,
      y: (c8.start.y + (c8.end?.y ?? c8.start.y)) / 2,
    }
    const hits = pathsNearPoint([c8, c31], point)
    expect(hits.map((item) => item.contactId).sort()).toEqual(['c31', 'c8'])
  })

  it('returns a single path when the pointer is only near one segment', () => {
    const hits = pathsNearPoint(
      [
        { rallyId: 'r1', contactId: 'a', start: { x: 10, y: 10 }, end: { x: 40, y: 10 } },
        { rallyId: 'r2', contactId: 'b', start: { x: 10, y: 80 }, end: { x: 40, y: 80 } },
      ],
      { x: 25, y: 12 },
    )
    expect(hits).toHaveLength(1)
    expect(hits[0]?.contactId).toBe('a')
  })
})
