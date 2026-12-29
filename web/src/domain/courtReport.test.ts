import { describe, expect, it } from 'vitest'
import type { Contact, MatchSet, Point, Project, Rally, Side, Skill } from '../schema.ts'
import { cloneSample } from '../sample.ts'
import { killKindFor, passGradeFor } from './attack.ts'
import { toDisplayPoint } from './court.ts'
import {
  areaCounts,
  areaPoint,
  areaSentence,
  attackCounts,
  contactAtTime,
  courtEvents,
  endpointOf,
  rateLabel,
  shapeOf,
} from './courtReport.ts'
import { matchingRallies, saveFilter, type FilterCriteria } from './filters.ts'

function contact(id: string, time: number, team: Side, skill: Skill, extra: Partial<Contact> = {}): Contact {
  return { id, time, team, playerId: null, skill, outcome: 'play', grade: '', phase: '', origin: { x: 2, y: 8 }, end: null, nextId: null, ...extra }
}

function rally(id: string, start: number, contacts: Contact[], extra: Partial<Rally> = {}): Rally {
  return { id, start, end: start + 5, winner: 'home', confirmed: true, contacts, ...extra }
}

function projectWith(rallies: Rally[], extra: Partial<MatchSet> = {}): Project {
  const project = cloneSample()
  const set = { ...project.sets[0]!, rallies, changes: [], ...extra }
  return { ...project, sets: [set], filters: [] }
}

/** An attack by `team` whose ball lands at `end`, given in camera metres. */
function attack(id: string, team: Side, end: Point | null, outcome = 'play', extra: Partial<Contact> = {}): Contact {
  return contact(id, 1, team, 'attack', { end, outcome, ...extra })
}

describe('pass grade link', () => {
  const reception = contact('r', 1, 'home', 'reception', { grade: '2' })
  const set = contact('s', 2, 'home', 'set')
  const hit = contact('a', 3, 'home', 'attack')

  it('takes the reception of the same side that led to the attack', () => {
    expect(passGradeFor([hit, reception, set], hit)).toBe('2')
    expect(passGradeFor([reception, set, hit], reception)).toBeNull()
  })

  it('keeps a reception without a grade as ungraded', () => {
    expect(passGradeFor([{ ...reception, grade: '' }, set, hit], hit)).toBe('ungraded')
    expect(passGradeFor([{ ...reception, grade: 'good' }, hit], hit)).toBe('ungraded')
  })

  it('does not link a transition attack back to the first reception', () => {
    const theirs = contact('b', 4, 'away', 'attack')
    const dig = contact('d', 5, 'home', 'dig')
    const again = contact('a2', 6, 'home', 'attack')
    expect(passGradeFor([reception, set, hit, theirs, dig, again], again)).toBeNull()
    expect(passGradeFor([reception, set, hit, again], again)).toBeNull()
    expect(passGradeFor([contact('o', 1, 'away', 'reception', { grade: '3' }), hit], hit)).toBeNull()
  })

  it('filters attacks by the grade', () => {
    const project = projectWith([
      rally('one', 0, [reception, set, hit]),
      rally('two', 10, [{ ...reception, grade: '' }, { ...hit, id: 'u', time: 3 }]),
    ])
    const ids = (criteria: FilterCriteria) => courtEvents(project, criteria).map((event) => event.contact.id)
    expect(ids({ passGrade: '2' })).toEqual(['a'])
    expect(ids({ passGrade: 'ungraded' })).toEqual(['u'])
    expect(ids({ passGrade: '0' })).toEqual([])
  })
})

describe('floor kills and kills off the block', () => {
  const kill = attack('a', 'home', { x: 10, y: 14 }, 'kill')
  const block = contact('b', 1.2, 'away', 'block', { origin: { x: 2, y: 9.2 } })

  it('separates them, linked or not', () => {
    expect(killKindFor([kill], kill)).toBe('floor')
    expect(killKindFor([kill, block], kill)).toBe('block')
    expect(killKindFor([block, { ...kill, nextId: 'b' }], { ...kill, nextId: 'b' })).toBe('block')
    expect(killKindFor([kill, { ...block, team: 'home' }], kill)).toBe('floor')
    expect(killKindFor([{ ...kill, outcome: 'play' }, block], { ...kill, outcome: 'play' })).toBeNull()
  })

  it('filters by the kind', () => {
    const project = projectWith([rally('one', 0, [kill, block]), rally('two', 10, [{ ...kill, id: 'clean' }])])
    expect(courtEvents(project, { killKind: 'floor' }).map((event) => event.contact.id)).toEqual(['clean'])
    expect(courtEvents(project, { killKind: 'block' }).map((event) => event.contact.id)).toEqual(['a'])
  })

  it('draws both segments of an attack off the block and of a stuff block', () => {
    expect(shapeOf([kill, block], kill)).toMatchObject({ via: { x: 2, y: 9.2 }, end: { x: 10, y: 14 }, endKind: 'block' })
    const stuffed = attack('a', 'home', { x: 2, y: 9.2 }, 'error', { nextId: 'b' })
    const stuff = { ...block, end: { x: 2.4, y: 7 } }
    expect(shapeOf([stuffed, stuff], stuffed)).toMatchObject({ via: { x: 2, y: 9.2 }, end: { x: 2.4, y: 7 } })
    expect(endpointOf([stuffed, stuff], stuffed)).toEqual({ x: 2, y: 9.2 })
  })

  it('ends an attack at the dig that shares its contact', () => {
    const hit = attack('a', 'home', { x: 1, y: 1 }, 'play', { nextId: 'd' })
    const dig = contact('d', 2, 'away', 'dig', { origin: { x: 6, y: 14, estimated: true } })
    expect(shapeOf([hit, dig], hit)).toMatchObject({ end: { x: 6, y: 14, estimated: true }, endKind: 'dig' })
  })
})

describe('film time', () => {
  it('picks the contact whose segment is playing', () => {
    const item = rally('one', 10, [contact('a', 11, 'home', 'serve'), contact('b', 12, 'away', 'reception')])
    expect(contactAtTime(item, 10.5)).toBeNull()
    expect(contactAtTime(item, 11.5)?.id).toBe('a')
    expect(contactAtTime(item, 12)?.id).toBe('b')
    expect(contactAtTime(item, 40)).toBeNull()
  })
})

const WHOLE: { x1: number; y1: number; x2: number; y2: number } = { x1: 0, y1: 9, x2: 9, y2: 18 }

describe('attack counts and drawn areas', () => {
  it('counts missing endpoints apart and never counts unconfirmed rallies', () => {
    const project = projectWith([
      rally('one', 0, [attack('a', 'home', { x: 3, y: 14 }, 'kill')]),
      rally('two', 10, [attack('b', 'home', { x: 4, y: 12 })]),
      rally('three', 20, [attack('c', 'home', null, 'kill')]),
      rally('four', 30, [attack('d', 'home', { x: 4, y: 12 }, 'kill')], { confirmed: false }),
    ])
    const events = courtEvents(project, { skill: 'attack' })
    expect(events).toHaveLength(4)
    expect(attackCounts(events)).toEqual({ attacks: 3, kills: 2, mapped: 2, unmapped: 1, unconfirmed: 1 })
    const counts = areaCounts(events, WHOLE)
    expect(counts).toMatchObject({ kills: 1, mapped: 2, unmapped: 1 })
    expect(areaSentence(counts)).toBe('1 kill on 2 mapped attacks ending here, 50% of mapped attacks, 1 other attack unmapped.')
  })

  it('leaves a confirmed replay out of the counts and the area, as match stats do', () => {
    const project = projectWith([
      rally('r1', 0, [attack('a', 'home', { x: 4, y: 14 }, 'kill')]),
      rally('r2', 10, [attack('b', 'home', { x: 4, y: 14 }, 'kill')], { winner: 'replay' }),
    ])
    const events = courtEvents(project, { skill: 'attack' })
    expect(events).toHaveLength(2)
    expect(attackCounts(events)).toMatchObject({ attacks: 1, kills: 1, mapped: 1, unconfirmed: 0 })
    expect(areaCounts(events, WHOLE)).toMatchObject({ kills: 1, mapped: 1 })
  })

  it('words the plan example', () => {
    expect(areaSentence({ kills: 6, mapped: 24, unmapped: 4, digEnds: 0, estimated: 0 }))
      .toBe('6 kills on 24 mapped attacks ending here, 25% of mapped attacks, 4 other attacks unmapped.')
  })

  it('reports an empty area as unavailable', () => {
    const events = courtEvents(projectWith([rally('one', 0, [attack('a', 'home', null)])]), {})
    expect(areaSentence(areaCounts(events, WHOLE))).toBe(
      '0 kills on 0 mapped attacks ending here, rate unavailable, 1 other attack unmapped.',
    )
    expect(rateLabel(0, 0)).toBe('unavailable')
  })

  it('keeps team view areas together across a side switch in the middle of a set', () => {
    const deep = { x: 3, y: 14 }
    const project = projectWith(
      [
        rally('before', 0, [attack('a', 'home', deep, 'kill')]),
        // After the switch the same spot on the opponent court is at the other camera coordinates.
        rally('after', 10, [attack('b', 'home', { x: 6, y: 4 }, 'kill')]),
      ],
      { near: 'home', changes: [{ id: 'sw', rallyId: 'after', kind: 'switch' }] },
    )
    const events = courtEvents(project, {})
    expect(events.map((event) => event.near)).toEqual(['home', 'away'])
    expect(areaCounts(events, { x1: 2.5, y1: 13.5, x2: 3.5, y2: 14.5 })).toMatchObject({ kills: 2, mapped: 2 })
    expect(areaCounts(events, { x1: 5.5, y1: 3.5, x2: 6.5, y2: 4.5 }).mapped).toBe(0)
  })

  it('converts a camera view rectangle to team metres and back', () => {
    const teamCorner = { x: 3, y: 14 }
    for (const near of ['home', 'away'] as const) {
      const camera = areaPoint(teamCorner, near, 'camera')
      expect(camera).toEqual(toDisplayPoint(teamCorner, near, 'team'))
      expect(areaPoint(camera, near, 'camera')).toEqual(teamCorner)
      expect(areaPoint(teamCorner, near, 'team')).toEqual(teamCorner)
    }
  })

  it('accepts corners in either order', () => {
    const events = courtEvents(projectWith([rally('one', 0, [attack('a', 'home', { x: 3, y: 14 })])]), {})
    expect(areaCounts(events, { x1: 4, y1: 15, x2: 2, y2: 13 }).mapped).toBe(1)
  })
})

describe('court filters', () => {
  it('uses the dated lineup for players on court', () => {
    const base = cloneSample()
    const bench = base.home.players[6]!.id
    const starter = base.sets[0]!.homeLineup[0]!
    const project = projectWith(
      [rally('one', 0, [attack('a', 'home', null)]), rally('two', 10, [attack('b', 'home', null)])],
      { changes: [{ id: 'sub', rallyId: 'two', kind: 'substitution', team: 'home', slot: 1, playerId: bench, lineupVersion: 1 }] },
    )
    const ids = (onCourt: string[]) => courtEvents(project, { onCourt }).map((event) => event.contact.id)
    expect(ids([bench])).toEqual(['b'])
    expect(ids([starter])).toEqual(['a'])
    expect(ids([bench, starter])).toEqual([])
  })

  it('combines attack type with other filters', () => {
    const project = projectWith([rally('one', 0, [attack('a', 'home', null, 'kill', { type: 'tip' }), attack('b', 'home', null, 'kill')])])
    expect(courtEvents(project, { attackType: 'tip', outcome: 'kill' }).map((event) => event.contact.id)).toEqual(['a'])
    expect(courtEvents(project, { attackType: 'unset' }).map((event) => event.contact.id)).toEqual(['b'])
  })

  it('keeps the court filters in a saved filter', () => {
    const criteria: FilterCriteria = { passGrade: 'ungraded', attackType: 'tip', killKind: 'block', onCourt: ['h1'], rotation: 2, rotationSide: 'away' }
    const project = saveFilter(cloneSample(), 'Court', criteria)
    const saved = project.filters.find((item) => item.name === 'Court')!
    expect(saved.criteria).toEqual(criteria)
    expect(matchingRallies(project, saved.criteria)).toEqual(matchingRallies(project, criteria))
    expect(matchingRallies(project, saved.criteria).length).toBeLessThan(matchingRallies(project, {}).length)
  })
})
