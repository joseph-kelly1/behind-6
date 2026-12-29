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
  lineupEvents: LineupEvent[]
}

export type LineupEvent = {
  changeId: string
  rallyId: string
  team: Side
  slot: number
  kind: 'substitution' | 'libero' | 'liberoReturn'
  playerIn: string
  playerOut: string
}

const LINEUP_CHANGE_KINDS = new Set(['substitution', 'libero', 'return'])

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

function applyLineupChange(
  change: LineupChange,
  homeLineup: string[],
  awayLineup: string[],
  liberoReplacements: Map<string, string>,
  activeLibero: Map<Side, string>,
  substitutionReplacements: Map<string, string[]>,
): string | null {
  if (!LINEUP_CHANGE_KINDS.has(change.kind)) return null
  if (change.lineupVersion !== 1) return null
  if ((change.team !== 'home' && change.team !== 'away') || !Number.isInteger(change.slot) || (change.slot ?? 0) < 1 || (change.slot ?? 0) > 6 || !change.playerId) {
    return `Lineup change ${change.id} needs a team, slot from 1 through 6 and player.`
  }
  const slot = change.slot ?? 0
  const lineup = change.team === 'home' ? homeLineup : awayLineup
  const slotIndex = slot - 1
  const replacementKey = `${change.team}:${slot}`
  const displacedPlayers = [
    ...[...substitutionReplacements.entries()].filter(([key]) => key.startsWith(`${change.team}:`)).flatMap(([, stack]) => stack),
    ...[...liberoReplacements.entries()].filter(([key]) => key.startsWith(`${change.team}:`)).map(([, playerId]) => playerId),
  ]
  if (change.kind === 'libero') {
    if (lineup[slotIndex] === change.playerId) return `Lineup change ${change.id} is a no-op.`
    if (activeLibero.has(change.team)) return `Lineup change ${change.id} would put two liberos on court for ${change.team}.`
    if (liberoReplacements.has(replacementKey)) return `Lineup change ${change.id} replaces an active libero slot.`
    if (displacedPlayers.includes(change.playerId)) return `Lineup change ${change.id} would move a player due to return in another slot.`
    if (lineup.includes(change.playerId)) return `Lineup change ${change.id} would place ${change.playerId} in two slots.`
    liberoReplacements.set(replacementKey, lineup[slotIndex]!)
    activeLibero.set(change.team, change.playerId)
    lineup[slotIndex] = change.playerId
    return null
  }
  if (change.kind === 'return' && liberoReplacements.has(replacementKey)) {
    const displaced = liberoReplacements.get(replacementKey)!
    if (lineup[slotIndex] !== change.playerId || activeLibero.get(change.team) !== change.playerId) {
      return `Lineup change ${change.id} does not match the active libero in slot ${slot}.`
    }
    lineup[slotIndex] = displaced
    liberoReplacements.delete(replacementKey)
    activeLibero.delete(change.team)
    return null
  }
  if (change.kind === 'return') {
    const stack = substitutionReplacements.get(replacementKey)
    if (!stack?.length || lineup[slotIndex] !== change.playerId) return `Lineup change ${change.id} has no matching substitution to return.`
    const displaced = stack.at(-1)!
    if (lineup.some((id, index) => index !== slotIndex && id === displaced)) return `Lineup change ${change.id} cannot return ${displaced} because that player is active in another slot.`
    stack.pop()
    if (!stack.length) substitutionReplacements.delete(replacementKey)
    lineup[slotIndex] = displaced
    return null
  }
  if (liberoReplacements.has(replacementKey)) return `Lineup change ${change.id} cannot substitute in a slot with an active libero.`
  if (lineup[slotIndex] === change.playerId) return `Lineup change ${change.id} is a no-op.`
  if (lineup.includes(change.playerId) && lineup[slotIndex] !== change.playerId) {
    return `Lineup change ${change.id} would place ${change.playerId} in two slots.`
  }
  if (displacedPlayers.includes(change.playerId)) return `Lineup change ${change.id} would move a player due to return in another slot.`
  const stack = substitutionReplacements.get(replacementKey) ?? []
  stack.push(lineup[slotIndex]!)
  substitutionReplacements.set(replacementKey, stack)
  lineup[slotIndex] = change.playerId
  return null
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
    } else {
      conflict = `Adjustment before rally ${change.rallyId} needs a team delta or both scores.`
    }
  } else if (change.kind === 'sanction' && change.team !== 'home' && change.team !== 'away') {
    conflict = `Sanction before rally ${change.rallyId} needs a team.`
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
  const liberoReplacements = new Map<string, string>()
  const activeLibero = new Map<Side, string>()
  const substitutionReplacements = new Map<string, string[]>()
  const conflicts: string[] = []
  const lineupEvents: LineupEvent[] = []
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

  const changeIds = new Set<string>()
  for (const change of set.changes ?? []) {
    if (change.id) {
      if (changeIds.has(change.id)) conflicts.push(`Duplicate change id ${change.id}.`)
      changeIds.add(change.id)
    }
    if (LINEUP_CHANGE_KINDS.has(change.kind)) {
      if (change.lineupVersion === 1) {
        if (!knownRallies.has(change.rallyId)) {
          conflicts.push(`Change ${change.id} names unknown rally ${change.rallyId}.`)
          continue
        }
        const list = changesByRally.get(change.rallyId) ?? []
        list.push(change)
        changesByRally.set(change.rallyId, list)
      }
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
      const before = { home: [...homeLineup], away: [...awayLineup] }
      const wasLibero = new Set(activeLibero.keys())
      const lineupConflict = applyLineupChange(change, homeLineup, awayLineup, liberoReplacements, activeLibero, substitutionReplacements)
      if (lineupConflict) conflicts.push(lineupConflict)
      else if (LINEUP_CHANGE_KINDS.has(change.kind) && change.lineupVersion === 1) {
        const team = change.team as Side
        const slot = change.slot as number
        const libero = change.kind === 'return' && wasLibero.has(team) && !activeLibero.has(team)
        lineupEvents.push({
          changeId: change.id,
          rallyId: change.rallyId,
          team,
          slot,
          kind: libero ? 'liberoReturn' : change.kind === 'libero' ? 'libero' : 'substitution',
          playerIn: (team === 'home' ? homeLineup : awayLineup)[slot - 1]!,
          playerOut: before[team][slot - 1]!,
        })
      }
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
    lineupEvents,
  }
}

export function rowForRally(set: MatchSet, rallyId: string): WalkRow | null {
  return scoreSet(set).rows.find((row) => row.rallyId === rallyId) ?? null
}
