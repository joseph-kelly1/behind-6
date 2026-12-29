import { newId } from '../ids.ts'
import type { Contact, LineupChange, MatchSet, Player, Project, Rally, Side, Skill, Team } from '../schema.ts'
import { syncLinkedEnds } from './court.ts'
import { scoreSet } from './score.ts'
import { markEarlierFilm } from './calibration.ts'

export function teamOf(project: Project, side: Side): Team {
  return side === 'home' ? project.home : project.away
}

// A blank number (a plain shirt) shows the name alone. Mirrors scoring/rules.py.
export function formatPlayer(player: Pick<Player, 'name' | 'number'>): string {
  const number = player.number.trim()
  return number ? `#${number} ${player.name}` : player.name
}

export function playerLabel(project: Project, side: Side, playerId: string | null): string {
  if (!playerId) {
    return 'Unknown'
  }
  const player = teamOf(project, side).players.find((item) => item.id === playerId)
  if (!player) {
    return 'Unknown'
  }
  return formatPlayer(player)
}

export function findSet(project: Project, setId: string): MatchSet | null {
  return project.sets.find((set) => set.id === setId) ?? null
}

export function replaceSet(project: Project, next: MatchSet): Project {
  return {
    ...project,
    sets: project.sets.map((set) => (set.id === next.id ? next : set)),
  }
}

export function defaultLineup(team: Team): string[] {
  return team.players.slice(0, 6).map((player) => player.id)
}

export function blankSet(project: Project, name: string, near: Side): MatchSet {
  return {
    id: newId(),
    name,
    videoId: null,
    duration: 0,
    fps: 30,
    near,
    firstServer: 'home',
    homeLineup: defaultLineup(project.home),
    awayLineup: defaultLineup(project.away),
    homeRotation: 1,
    awayRotation: 1,
    complete: false,
    rallies: [],
  }
}

export function blankProject(): Project {
  const homePlayers: Player[] = Array.from({ length: 6 }, (_, index) => ({
    id: `home-${index + 1}`,
    name: `Home ${index + 1}`,
    number: String(index + 1),
  }))
  const awayPlayers: Player[] = Array.from({ length: 6 }, (_, index) => ({
    id: `away-${index + 1}`,
    name: `Away ${index + 1}`,
    number: String(index + 1),
  }))
  const project: Project = {
    version: 1,
    revision: 1,
    name: 'Blank project',
    home: { name: 'Home', players: homePlayers },
    away: { name: 'Away', players: awayPlayers },
    sets: [],
    filters: [],
  }
  return {
    ...project,
    sets: [blankSet(project, 'Set 1', 'home')],
  }
}

export function updateRally(set: MatchSet, rallyId: string, patch: Partial<Rally>): MatchSet {
  return {
    ...set,
    complete: false,
    rallies: set.rallies.map((rally) => (rally.id === rallyId ? { ...rally, ...patch, id: rally.id } : rally)),
  }
}

function keepsVerifiedPoint(patch: Partial<Contact>): boolean {
  return patch.skill === undefined && patch.outcome === undefined && patch.team === undefined
}

export function updateContact(set: MatchSet, rallyId: string, contactId: string, patch: Partial<Contact>): MatchSet {
  const retain = keepsVerifiedPoint(patch)
  return {
    ...set,
    complete: retain ? set.complete : false,
    rallies: set.rallies.map((rally) => {
      if (rally.id !== rallyId) {
        return rally
      }
      const contacts = syncLinkedEnds(
        rally.contacts.map((contact) => (contact.id === contactId ? { ...contact, ...patch, id: contact.id } : contact)),
      )
      return { ...rally, contacts, confirmed: retain ? rally.confirmed : false }
    }),
  }
}

export function relinkVideo(set: MatchSet, videoId: string, duration: number, fps: number): MatchSet {
  const next = { ...set, videoId, duration, fps }
  return videoId === set.videoId ? next : markEarlierFilm(next)
}

export function addContact(
  set: MatchSet,
  rallyId: string,
  input: {
    time: number
    team: Side
    skill: Skill
    playerId: string | null
  },
): { set: MatchSet; contactId: string } {
  const rally = set.rallies.find((item) => item.id === rallyId)
  const contact: Contact = {
    id: newId(),
    time: input.time,
    team: input.team,
    playerId: input.playerId,
    skill: input.skill,
    outcome: input.skill === 'dig' ? 'dig' : 'play',
    grade: '',
    phase: '',
    origin: null,
    end: null,
    nextId: null,
  }
  if (!rally) {
    return { set, contactId: contact.id }
  }
  const contacts = [...rally.contacts, contact].sort((a, b) => a.time - b.time)
  const previousAttack = [...contacts]
    .reverse()
    .find((item) => item.id !== contact.id && item.skill === 'attack' && item.time <= contact.time)
  const linked =
    contact.skill === 'dig' && previousAttack
      ? contacts.map((item) => (item.id === previousAttack.id ? { ...item, nextId: contact.id } : item))
      : contacts
  return {
    contactId: contact.id,
    set: {
      ...set,
      complete: false,
      rallies: set.rallies.map((item) =>
        item.id === rallyId ? { ...item, contacts: syncLinkedEnds(linked), confirmed: false } : item,
      ),
    },
  }
}

export function addSetChange(set: MatchSet, change: LineupChange): MatchSet {
  return {
    ...set,
    complete: false,
    changes: [...(set.changes ?? []), change],
  }
}

export function scoreCheck(
  set: MatchSet,
  expectedHome: number,
  expectedAway: number,
): { ok: boolean; homeScore: number; awayScore: number } {
  const scored = scoreSet(set)
  return {
    ok: scored.homeScore === expectedHome && scored.awayScore === expectedAway,
    homeScore: scored.homeScore,
    awayScore: scored.awayScore,
  }
}

export function canComplete(set: MatchSet): boolean {
  return set.rallies.length > 0 && set.rallies.every((rally) => rally.confirmed && rally.winner !== null)
}
