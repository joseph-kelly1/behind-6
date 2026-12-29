import type { MatchSet, Project, Side, StatLine } from '../schema.ts'
import { terminalPoint } from './matchStats.ts'
import { otherSide, scoreSet } from './score.ts'

function emptyLine(team: Side, playerId: string | null): StatLine {
  return {
    team,
    playerId,
    attacks: 0,
    kills: 0,
    errors: 0,
    digs: 0,
    aces: 0,
    pointsConceded: 0,
  }
}

function lineKey(team: Side, playerId: string | null): string {
  return `${team}:${playerId ?? ''}`
}

function isDigCredit(outcome: string): boolean {
  return outcome === 'dig' || outcome === 'play' || outcome === ''
}

export function verifiedStats(project: Project, setId?: string): StatLine[] {
  const lines = new Map<string, StatLine>()
  const unknownTeams = new Set<Side>()

  for (const team of ['home', 'away'] as Side[]) {
    const roster = team === 'home' ? project.home.players : project.away.players
    for (const player of roster) {
      lines.set(lineKey(team, player.id), emptyLine(team, player.id))
    }
  }

  const touch = (team: Side, playerId: string | null): StatLine => {
    const key = lineKey(team, playerId)
    const existing = lines.get(key)
    if (existing) {
      return existing
    }
    const created = emptyLine(team, playerId)
    lines.set(key, created)
    return created
  }

  const sets: MatchSet[] = setId ? project.sets.filter((set) => set.id === setId) : project.sets

  for (const set of sets) {
    for (const rally of set.rallies) {
      if (!rally.confirmed || rally.winner === 'replay') {
        continue
      }
      const fault = rally.winner ? terminalPoint(rally, otherSide(rally.winner)).fault : null
      for (const contact of rally.contacts) {
        if (contact.playerId === null) {
          unknownTeams.add(contact.team)
        }
        const row = touch(contact.team, contact.playerId)
        if (contact.skill === 'attack') {
          row.attacks += 1
          if (contact.outcome === 'kill') {
            row.kills += 1
          }
          if (contact.outcome === 'error') {
            row.errors += 1
          }
        }
        if (contact.skill === 'serve' && contact.outcome === 'ace') {
          row.aces += 1
        }
        if (contact.skill === 'dig' && isDigCredit(contact.outcome)) {
          row.digs += 1
        }
        if (contact === fault) {
          row.pointsConceded += 1
        }
      }
    }
  }

  for (const team of unknownTeams) {
    touch(team, null)
  }

  const order: StatLine[] = []
  for (const team of ['home', 'away'] as Side[]) {
    const roster = team === 'home' ? project.home.players : project.away.players
    for (const player of roster) {
      const row = lines.get(lineKey(team, player.id))
      if (row) {
        order.push(row)
      }
    }
    const unknown = lines.get(lineKey(team, null))
    if (unknown) {
      order.push(unknown)
    }
  }
  return order
}

export function teamPointsConceded(set: MatchSet): { home: number; away: number } {
  const scored = scoreSet(set)
  return { home: scored.awayScore, away: scored.homeScore }
}

export function hittingPercentage(kills: number, errors: number, attempts: number): number | null {
  if (attempts <= 0) {
    return null
  }
  return (kills - errors) / attempts
}

export function formatHitting(value: number | null): string {
  if (value === null) {
    return 'unavailable'
  }
  const rounded = Math.round(value * 1000) / 1000
  const sign = rounded < 0 ? '-' : ''
  const abs = Math.abs(rounded)
  return `${sign}${abs.toFixed(3).replace(/^0/, '')}`
}
