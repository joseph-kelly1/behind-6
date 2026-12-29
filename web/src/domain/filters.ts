import { attackTypeOf, killKindFor, passGradeFor, type KillKind, type PassGrade } from './attack.ts'
import { scoreSet } from './score.ts'
import type { Contact, MatchSet, Project, Rally, SavedFilter, Side, Skill } from '../schema.ts'

export type FilterCriteria = {
  setId?: string
  team?: Side
  playerId?: string
  skill?: Skill
  outcome?: string
  rotation?: number
  rotationSide?: Side
  phase?: string
  confirmedOnly?: boolean
  result?: 'scored' | 'conceded'
  side?: Side
  passGrade?: PassGrade
  attackType?: string
  killKind?: KillKind
  onCourt?: string[]
}

export type RallyMatch = {
  set: MatchSet
  rally: Rally
  contacts: Contact[]
}

function asCriteria(value: SavedFilter['criteria'] | FilterCriteria): FilterCriteria {
  const criteria: FilterCriteria = {}
  if (typeof value.setId === 'string') criteria.setId = value.setId
  if (value.team === 'home' || value.team === 'away') criteria.team = value.team
  if (typeof value.playerId === 'string') criteria.playerId = value.playerId
  if (
    value.skill === 'attack' ||
    value.skill === 'dig' ||
    value.skill === 'serve' ||
    value.skill === 'reception' ||
    value.skill === 'set' ||
    value.skill === 'block'
  ) {
    criteria.skill = value.skill
  }
  if (typeof value.outcome === 'string') criteria.outcome = value.outcome
  if (typeof value.rotation === 'number') criteria.rotation = value.rotation
  if (value.rotationSide === 'home' || value.rotationSide === 'away') criteria.rotationSide = value.rotationSide
  if (typeof value.phase === 'string') criteria.phase = value.phase
  if (typeof value.confirmedOnly === 'boolean') criteria.confirmedOnly = value.confirmedOnly
  if (value.result === 'scored' || value.result === 'conceded') criteria.result = value.result
  if (value.side === 'home' || value.side === 'away') criteria.side = value.side
  const grade = value.passGrade
  if (grade === '0' || grade === '1' || grade === '2' || grade === '3' || grade === 'ungraded') criteria.passGrade = grade
  if (typeof value.attackType === 'string') criteria.attackType = value.attackType
  if (value.killKind === 'floor' || value.killKind === 'block') criteria.killKind = value.killKind
  if (Array.isArray(value.onCourt)) {
    const ids = value.onCourt.filter((id): id is string => typeof id === 'string')
    if (ids.length > 0) criteria.onCourt = ids
  }
  return criteria
}

function contactMatches(contact: Contact, rally: Rally, criteria: FilterCriteria, rotation: number): boolean {
  if (criteria.passGrade && passGradeFor(rally.contacts, contact) !== criteria.passGrade) return false
  if (criteria.attackType && (contact.skill !== 'attack' || attackTypeOf(contact) !== criteria.attackType)) return false
  if (criteria.killKind && killKindFor(rally.contacts, contact) !== criteria.killKind) return false
  if (criteria.team && contact.team !== criteria.team) return false
  if (criteria.playerId === 'unknown' && contact.playerId !== null) return false
  if (criteria.playerId && criteria.playerId !== 'unknown' && contact.playerId !== criteria.playerId) return false
  if (criteria.skill && contact.skill !== criteria.skill) return false
  if (criteria.outcome && contact.outcome !== criteria.outcome) return false
  if (criteria.phase && contact.phase !== criteria.phase) return false
  if (criteria.rotation && rotation !== criteria.rotation) return false
  return true
}

function rallyResultMatches(rally: Rally, criteria: FilterCriteria): boolean {
  if (!criteria.result) {
    return true
  }
  const side = criteria.side ?? 'home'
  if (rally.winner !== 'home' && rally.winner !== 'away') {
    return false
  }
  if (criteria.result === 'scored') {
    return rally.winner === side
  }
  return rally.winner !== side
}

export function matchingRallies(project: Project, raw: SavedFilter['criteria'] | FilterCriteria): RallyMatch[] {
  const criteria = asCriteria(raw)
  const confirmedOnly = criteria.confirmedOnly !== false
  const matches: RallyMatch[] = []

  for (const set of project.sets) {
    if (criteria.setId && set.id !== criteria.setId) {
      continue
    }
    const scored = scoreSet(set)
    for (const rally of set.rallies) {
      if (confirmedOnly && !rally.confirmed) {
        continue
      }
      if (!rallyResultMatches(rally, criteria)) {
        continue
      }
      const row = scored.rows.find((item) => item.rallyId === rally.id)
      if (criteria.onCourt) {
        const onCourt = [...(row?.homeLineup ?? set.homeLineup), ...(row?.awayLineup ?? set.awayLineup)]
        if (!criteria.onCourt.every((id) => onCourt.includes(id))) {
          continue
        }
      }
      const contacts = rally.contacts.filter((contact) => {
        const rotationTeam = criteria.rotationSide ?? contact.team
        const rotation =
          rotationTeam === 'home' ? (row?.homeRotation ?? set.homeRotation) : (row?.awayRotation ?? set.awayRotation)
        return contactMatches(contact, rally, criteria, rotation)
      })
      const hasContactFilter = Boolean(
        criteria.team ||
          criteria.playerId ||
          criteria.skill ||
          criteria.outcome ||
          criteria.phase ||
          criteria.rotation ||
          criteria.passGrade ||
          criteria.attackType ||
          criteria.killKind,
      )
      if (hasContactFilter && contacts.length === 0) {
        continue
      }
      matches.push({ set, rally, contacts: hasContactFilter ? contacts : rally.contacts })
    }
  }

  return matches
}

export function uniqueRallyIntervals(matches: RallyMatch[]): Array<{ id: string; start: number; end: number; videoId: string | null }> {
  const seen = new Set<string>()
  const intervals: Array<{ id: string; start: number; end: number; videoId: string | null }> = []
  for (const match of matches) {
    if (seen.has(match.rally.id)) {
      continue
    }
    seen.add(match.rally.id)
    intervals.push({
      id: match.rally.id,
      start: match.rally.start,
      end: match.rally.end,
      videoId: match.set.videoId,
    })
  }
  return intervals
}

export function saveFilter(project: Project, name: string, criteria: FilterCriteria): Project {
  const next = project.filters.filter((item) => item.name !== name)
  next.push({ name, criteria })
  return { ...project, filters: next }
}
