import type { MatchSet, ScoreRow, Side } from '../schema.ts'

export type ScoreState = {
  rows: ScoreRow[]
  homeScore: number
  awayScore: number
  server: Side
  homeRotation: number
  awayRotation: number
}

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

export function scoreSet(set: MatchSet): ScoreState {
  let homeScore = 0
  let awayScore = 0
  let server: Side = set.firstServer
  let homeRotation = set.homeRotation
  let awayRotation = set.awayRotation
  const rows: ScoreRow[] = []

  for (const rally of set.rallies) {
    rows.push({
      rallyId: rally.id,
      homeScore,
      awayScore,
      server,
      homeRotation,
      awayRotation,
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

  return { rows, homeScore, awayScore, server, homeRotation, awayRotation }
}

export function rowForRally(set: MatchSet, rallyId: string): ScoreRow | null {
  return scoreSet(set).rows.find((row) => row.rallyId === rallyId) ?? null
}
