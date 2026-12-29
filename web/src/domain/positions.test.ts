import { describe, expect, it } from 'vitest'
import type { TrackedPlayer } from '../positions.ts'
import { clock, countSummary, dotAt, fromDiagramClick, needsCheck, sampleAt, shortName, toDiagram } from './positions.ts'

const player = (extra: Partial<TrackedPlayer>): TrackedPlayer => ({
  playerId: 'h1', position: 1, source: 'expected', clear: false, at: null, usual: { x: 7.5, y: 2 },
  seenAtServe: false, anchor: null, entryIds: [], ...extra,
})

describe('positions helpers', () => {
  it('takes the nearest sample close to the film time', () => {
    const path = [[1, 2, 3, 0, 0, 1, 1], [1.4, 4, 3, 0, 0, 1, 1]] as [number, number, number, number, number, number, number][]
    expect(sampleAt(path, 1.3)?.[1]).toBe(4)
    expect(sampleAt(path, 3)).toBeNull()
  })

  it('says how sure each dot may look', () => {
    expect(dotAt(player({}), 1)).toEqual({ x: 7.5, y: 2, kind: 'usual' })
    expect(dotAt(player({ at: { x: 1, y: 1 } }), 1).kind).toBe('entered')
    const seen = player({ seenAtServe: true, at: { x: 1, y: 1 }, path: [[2, 3, 4, 0, 0, 1, 1]] })
    expect(dotAt(seen, 1)).toEqual({ x: 1, y: 1, kind: 'seen' })
    expect(dotAt(seen, 2.1)).toEqual({ x: 3, y: 4, kind: 'seen' })
    expect(dotAt(seen, 4)).toEqual({ x: 3, y: 4, kind: 'last' })
  })

  it('maps a diagram click back to court metres and keeps points inside', () => {
    const rect = { left: 10, top: 20, width: 300, height: 300 }
    expect(fromDiagramClick({ clientX: 70, clientY: 220 }, rect)).toEqual({ x: 0, y: 0 })
    expect(toDiagram({ x: 0, y: 0 })).toEqual({ x: 3, y: 10 })
    expect(toDiagram({ x: 40, y: -40 })).toEqual({ x: 15, y: 15 })
    expect(fromDiagramClick({ clientX: 0, clientY: 0 }, { ...rect, width: 0 })).toBeNull()
  })

  it('shortens a name only while it stays unique', () => {
    const players = [{ id: 'a', name: 'Ari Cole' }, { id: 'b', name: 'Sam Lee' }, { id: 'c', name: 'Sam Diaz' }]
    expect(shortName('a', players, 'x')).toBe('Ari')
    expect(shortName('b', players, 'x')).toBe('Sam Lee')
    expect(shortName('z', players, 'x')).toBe('x')
  })

  it('asks to check unclear names but not players nobody saw', () => {
    expect(needsCheck(player({ source: 'rotation' }))).toBe(true)
    expect(needsCheck(player({}))).toBe(false)
    expect(countSummary([])).toBe('0 ready, 0 out of date, 0 not tracked yet, 0 skipped.')
    expect(clock(67.7)).toBe('1:07')
  })
})
