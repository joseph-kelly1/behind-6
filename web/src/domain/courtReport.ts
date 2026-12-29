import type { Contact, MatchSet, Point, Project, Rally, Side } from '../schema.ts'
import { blockTouch, inFilmOrder } from './attack.ts'
import { resolvedEnd, toDisplayPoint, type CourtView } from './court.ts'
import { matchingRallies, type FilterCriteria } from './filters.ts'
import { scoreSet } from './score.ts'

export type EndKind = 'dig' | 'block' | 'contact' | 'stored' | 'missing'

export type Shape = {
  start: Point | null
  via: Point | null
  end: Point | null
  endKind: EndKind
}

export type CourtEvent = {
  key: string
  set: MatchSet
  rally: Rally
  rallyNumber: number
  contact: Contact
  near: Side
  shape: Shape
}

/** Where the contact's ball was next observed. An attack that touched a block ends at the block. */
export function endpointOf(contacts: Contact[], contact: Contact): Point | null {
  return resolvedEnd(contact, contacts) ?? blockTouch(contacts, contact)?.origin ?? null
}

function endKindOf(contacts: Contact[], contact: Contact): EndKind {
  if (!endpointOf(contacts, contact)) return 'missing'
  const block = blockTouch(contacts, contact)
  if (block?.origin) return 'block'
  const next = contacts.find((item) => item.id === contact.nextId)
  if (!next?.origin) return 'stored'
  return next.skill === 'dig' || next.skill === 'block' ? next.skill : 'contact'
}

export function shapeOf(contacts: Contact[], contact: Contact): Shape {
  const block = blockTouch(contacts, contact)
  const endKind = endKindOf(contacts, contact)
  if (block?.origin) {
    const touch = block.origin
    const unlinked = block.id !== contact.nextId ? contact.end : null
    const after = resolvedEnd(block, contacts) ?? unlinked
    if (after && (after.x !== touch.x || after.y !== touch.y)) {
      return { start: contact.origin, via: touch, end: after, endKind }
    }
    return { start: contact.origin, via: null, end: touch, endKind }
  }
  return { start: contact.origin, via: null, end: endpointOf(contacts, contact), endKind }
}

export function courtEvents(project: Project, criteria: FilterCriteria): CourtEvent[] {
  const nearBySet = new Map<string, Map<string, Side>>()
  return matchingRallies(project, { ...criteria, confirmedOnly: false }).flatMap(({ set, rally, contacts }) => {
    let near = nearBySet.get(set.id)
    if (!near) {
      near = new Map(scoreSet(set).rows.map((row) => [row.rallyId, row.near]))
      nearBySet.set(set.id, near)
    }
    const rallyNear = near.get(rally.id) ?? set.near
    const rallyNumber = set.rallies.findIndex((item) => item.id === rally.id) + 1
    return inFilmOrder(contacts).map((contact) => ({
      key: `${set.id}/${rally.id}/${contact.id}`,
      set,
      rally,
      rallyNumber,
      contact,
      near: rallyNear,
      shape: shapeOf(rally.contacts, contact),
    }))
  })
}

/** The contact whose segment covers this film time. */
export function contactAtTime(rally: Rally, time: number): Contact | null {
  if (time < rally.start || time > rally.end) return null
  return inFilmOrder(rally.contacts).filter((contact) => contact.time <= time + 0.05).at(-1) ?? null
}

export type AttackCounts = {
  attacks: number
  kills: number
  mapped: number
  unmapped: number
  unconfirmed: number
}

/** A replay awards no credit, so it stays out of the totals like an unconfirmed rally. */
function confirmedAttacks(events: CourtEvent[]): CourtEvent[] {
  return events.filter(
    (event) => event.contact.skill === 'attack' && event.rally.confirmed && (event.rally.winner === 'home' || event.rally.winner === 'away'),
  )
}

export function attackCounts(events: CourtEvent[]): AttackCounts {
  const attacks = confirmedAttacks(events)
  const mapped = attacks.filter((event) => endpointOf(event.rally.contacts, event.contact)).length
  return {
    attacks: attacks.length,
    kills: attacks.filter((event) => event.contact.outcome === 'kill').length,
    mapped,
    unmapped: attacks.length - mapped,
    unconfirmed: events.filter((event) => event.contact.skill === 'attack' && !event.rally.confirmed).length,
  }
}

/** A rectangle in team view metres: the home team is on the side where y is under 9. */
export type Area = { x1: number; y1: number; x2: number; y2: number }

/**
 * Converts between team view metres and the drawn court. The camera view follows the
 * side of one rally. The conversion is its own inverse.
 */
export function areaPoint(point: Point, near: Side, view: CourtView): Point {
  return view === 'team' ? point : toDisplayPoint(point, near, 'team')
}

export type AreaCounts = {
  kills: number
  mapped: number
  unmapped: number
  digEnds: number
  estimated: number
}

export function areaCounts(events: CourtEvent[], area: Area): AreaCounts {
  const inside = confirmedAttacks(events).filter((event) => {
    const end = endpointOf(event.rally.contacts, event.contact)
    if (!end) return false
    const point = toDisplayPoint(end, event.near, 'team')
    return (
      point.x >= Math.min(area.x1, area.x2) &&
      point.x <= Math.max(area.x1, area.x2) &&
      point.y >= Math.min(area.y1, area.y2) &&
      point.y <= Math.max(area.y1, area.y2)
    )
  })
  return {
    kills: inside.filter((event) => event.contact.outcome === 'kill').length,
    mapped: inside.length,
    unmapped: attackCounts(events).unmapped,
    digEnds: inside.filter((event) => event.shape.endKind === 'dig').length,
    estimated: inside.filter((event) => endpointOf(event.rally.contacts, event.contact)?.estimated).length,
  }
}

export function rateLabel(numerator: number, denominator: number): string {
  return denominator === 0 ? 'unavailable' : `${Math.round((numerator / denominator) * 100)}%`
}

export function countOf(count: number, noun: string): string {
  return `${count} ${noun}${count === 1 ? '' : 's'}`
}

export function areaSentence(counts: AreaCounts): string {
  const rate = counts.mapped === 0 ? 'rate unavailable' : `${rateLabel(counts.kills, counts.mapped)} of mapped attacks`
  return `${countOf(counts.kills, 'kill')} on ${countOf(counts.mapped, 'mapped attack')} ending here, ${rate}, ${countOf(counts.unmapped, 'other attack')} unmapped.`
}

export type AreaText = { x1: string; x2: string; y1: string; y2: string }

/** What the court view is showing. The area holds the typed text so a half entered number survives. */
export type CourtSelection = {
  criteria: FilterCriteria
  wholeMatch: boolean
  fullRally: boolean
  area: AreaText
}

export const EMPTY_AREA: AreaText = { x1: '', x2: '', y1: '', y2: '' }

export const DEFAULT_COURT: CourtSelection = {
  criteria: { skill: 'attack' },
  wholeMatch: false,
  fullRally: false,
  area: EMPTY_AREA,
}
