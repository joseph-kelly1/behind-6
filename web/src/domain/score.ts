import type { LineupChange, MatchSet, Side } from '../schema.ts'

export type WalkRow = {
  rallyId: string
  homeScore: number
  awayScore: number
  server: Side
  homeRotation: number
  awayRotation: number
  homeLineup: string[]
  awayLineup: string[]
  near: Side
  serverPlayerId: string | null
}

export type ScoreState = {
  rows: WalkRow[]
  homeScore: number
  awayScore: number
  server: Side
  homeRotation: number
  awayRotation: number
  homeLineup: string[]
  awayLineup: string[]
  near: Side
  conflicts: string[]
}

const SKIPPED_LINEUP_KINDS = new Set(['substitution', 'libero', 'return'])

export function otherSide(side: Side): Side {
  return side === 'home' ? 'away' : 'home'
}

export function nextRotation(rotation: number): number {
  const current = rotation < 1 ? 1 : rotation
  return current >= 6 ? 1 : current + 1
}

export function servingPlayerId(lineup: string[], rotation: number): string | null {
  if (lineup.length === 0) {
    return null
  }
  const index = ((rotation < 1 ? 1 : rotation) - 1) % lineup.length
  return lineup[index] ?? null
}

export function referenceRotation(row: Pick<WalkRow, 'homeRotation' | 'awayRotation'>, rotationTeam: Side): number {
  return rotationTeam === 'away' ? row.awayRotation : row.homeRotation
}

function cloneLineup(lineup: string[]): string[] {
  return lineup.slice(0, 6)
}

function applyScoreChange(
  change: LineupChange,
  homeScore: number,
  awayScore: number,
  homeRotation: number,
  awayRotation: number,
  server: Side,
  near: Side,
): {
  homeScore: number
  awayScore: number
  homeRotation: number
  awayRotation: number
  server: Side
  near: Side
  conflict: string | null
} {
  let conflict: string | null = null
  if (change.kind === 'switch') {
    near = otherSide(near)
  } else if (change.kind === 'adjustment') {
    if (typeof change.homeScore === 'number' && typeof change.awayScore === 'number') {
      homeScore = change.homeScore
      awayScore = change.awayScore
    } else if ((change.team === 'home' || change.team === 'away') && typeof change.delta === 'number') {
      if (change.team === 'home') {
        homeScore += change.delta
      } else {
        awayScore += change.delta
      }
    }
  } else if (change.kind === 'sanction' && (change.team === 'home' || change.team === 'away')) {
    const delta = typeof change.delta === 'number' ? change.delta : 1
    const other = otherSide(change.team)
    if (other === 'home') {
      homeScore += delta
    } else {
      awayScore += delta
    }
    if (server === change.team) {
      if (other === 'home') {
        homeRotation = nextRotation(homeRotation)
      } else {
        awayRotation = nextRotation(awayRotation)
      }
      server = other
    }
  } else if (change.kind === 'checkpoint') {
    const expectedHome = typeof change.homeScore === 'number' ? change.homeScore : homeScore
    const expectedAway = typeof change.awayScore === 'number' ? change.awayScore : awayScore
    if (expectedHome !== homeScore || expectedAway !== awayScore) {
      conflict = `Checkpoint before rally ${change.rallyId} expected ${expectedHome} to ${expectedAway} but the film shows ${homeScore} to ${awayScore}.`
    }
    homeScore = expectedHome
    awayScore = expectedAway
  }
  return { homeScore, awayScore, homeRotation, awayRotation, server, near, conflict }
}

export function scoreSet(set: MatchSet): ScoreState {
  let homeScore = 0
  let awayScore = 0
  let server: Side = set.firstServer
  let homeRotation = set.homeRotation
  let awayRotation = set.awayRotation
  let near: Side = set.near
  const homeLineup = cloneLineup(set.homeLineup)
  const awayLineup = cloneLineup(set.awayLineup)
  const rows: WalkRow[] = []
  const conflicts: string[] = []
  const changesByRally = new Map<string, LineupChange[]>()
  const knownRallies = new Set(set.rallies.map((rally) => rally.id))

  if (set.homeLineup.length !== 6) {
    conflicts.push('Home lineup must keep six starting slots.')
  }
  if (set.awayLineup.length !== 6) {
    conflicts.push('Away lineup must keep six starting slots.')
  }
  for (const [key, values] of [
    ['homeSetters', set.homeSetters],
    ['awaySetters', set.awaySetters],
  ] as const) {
    if (!values) continue
    if (values.some((slot) => slot < 1 || slot > 6)) {
      conflicts.push(`${key} must use slot numbers 1 through 6.`)
    } else if (values.length > 2) {
      conflicts.push(`${key} can name one or two setter slots.`)
    }
  }

  for (const change of set.changes ?? []) {
    if (SKIPPED_LINEUP_KINDS.has(change.kind)) {
      continue
    }
    if (!knownRallies.has(change.rallyId)) {
      conflicts.push(`Change ${change.id} names unknown rally ${change.rallyId}.`)
      continue
    }
    const list = changesByRally.get(change.rallyId) ?? []
    list.push(change)
    changesByRally.set(change.rallyId, list)
  }

  for (const rally of set.rallies) {
    for (const change of changesByRally.get(rally.id) ?? []) {
      const next = applyScoreChange(change, homeScore, awayScore, homeRotation, awayRotation, server, near)
      homeScore = next.homeScore
      awayScore = next.awayScore
      homeRotation = next.homeRotation
      awayRotation = next.awayRotation
      server = next.server
      near = next.near
      if (next.conflict) {
        conflicts.push(next.conflict)
      }
    }

    const servingLineup = server === 'home' ? homeLineup : awayLineup
    const servingRotation = server === 'home' ? homeRotation : awayRotation
    rows.push({
      rallyId: rally.id,
      homeScore,
      awayScore,
      server,
      homeRotation,
      awayRotation,
      homeLineup: [...homeLineup],
      awayLineup: [...awayLineup],
      near,
      serverPlayerId: servingPlayerId(servingLineup, servingRotation),
    })

    if (!rally.confirmed) {
      continue
    }
    if (rally.winner === 'home' || rally.winner === 'away') {
      if (rally.winner === 'home') {
        homeScore += 1
      } else {
        awayScore += 1
      }
      if (rally.winner !== server) {
        if (rally.winner === 'home') {
          homeRotation = nextRotation(homeRotation)
        } else {
          awayRotation = nextRotation(awayRotation)
        }
        server = rally.winner
      }
    }
  }

  return {
    rows,
    homeScore,
    awayScore,
    server,
    homeRotation,
    awayRotation,
    homeLineup,
    awayLineup,
    near,
    conflicts,
  }
}

export function rowForRally(set: MatchSet, rallyId: string): WalkRow | null {
  return scoreSet(set).rows.find((row) => row.rallyId === rallyId) ?? null
}
