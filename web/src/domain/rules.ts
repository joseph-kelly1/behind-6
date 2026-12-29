import type { MatchSet, Project, Side } from '../schema.ts'
import { formatPlayer } from './project.ts'
import { scoreSet, type ScoreState } from './score.ts'

// Mirrors scoring/rules.py. Every rule is optional and a missing rule is not checked.
export const NUMBER_RULES = {
  pointsToWinSet: 1,
  pointsToWinDecidingSet: 1,
  winBy: 1,
  pointCap: 1,
  setsInMatch: 1,
  substitutionsPerSet: 0,
} as const
export const FLAG_RULES = ['reentryOnlyForReplacedPlayer', 'liberoMayServe', 'liberoBackRowOnly'] as const

export type NumberRule = keyof typeof NUMBER_RULES
export type FlagRule = (typeof FLAG_RULES)[number]
export type Rules = Partial<Record<NumberRule, number> & Record<FlagRule, boolean>>

export const RULE_PRESETS: Array<{ name: string; rules: Rules }> = [
  {
    name: "NCAA women's indoor",
    rules: {
      pointsToWinSet: 25,
      pointsToWinDecidingSet: 15,
      winBy: 2,
      setsInMatch: 5,
      substitutionsPerSet: 15,
      reentryOnlyForReplacedPlayer: false,
      liberoMayServe: true,
      liberoBackRowOnly: true,
    },
  },
  {
    name: 'FIVB indoor',
    rules: {
      pointsToWinSet: 25,
      pointsToWinDecidingSet: 15,
      winBy: 2,
      setsInMatch: 5,
      substitutionsPerSet: 6,
      reentryOnlyForReplacedPlayer: true,
      liberoMayServe: false,
      liberoBackRowOnly: true,
    },
  },
]

export type RuleWarning = {
  code: 'excessSubstitution' | 'illegalReentry' | 'liberoFrontRow' | 'liberoServe' | 'playAfterSetWon' | 'setEndedEarly'
  setId: string
  rallyId: string | null
  team: Side | null
  message: string
}

type Warn = (code: RuleWarning['code'], rallyId: string | null, team: Side | null, text: string) => void

const SIDES: Side[] = ['home', 'away']

/** Keep only the known rules that hold a usable value. */
export function usableRules(stored: Record<string, unknown> | null | undefined): Rules {
  const rules: Rules = {}
  for (const [key, lowest] of Object.entries(NUMBER_RULES) as Array<[NumberRule, number]>) {
    const value = stored?.[key]
    if (typeof value === 'number' && Number.isInteger(value) && value >= lowest) rules[key] = value
  }
  for (const key of FLAG_RULES) {
    const value = stored?.[key]
    if (typeof value === 'boolean') rules[key] = value
  }
  return rules
}

export function ruleWarnings(project: Project, setId?: string): RuleWarning[] {
  const rules = usableRules(project.rules)
  if (Object.keys(rules).length === 0) return []
  const warnings: RuleWarning[] = []
  project.sets.forEach((set, index) => {
    if (!setId || set.id === setId) checkSet(project, set, index + 1, rules, warnings)
  })
  return warnings
}

function playerName(project: Project, team: Side, playerId: string): string {
  const person = project[team].players.find((player) => player.id === playerId)
  return person ? formatPlayer(person) : playerId
}

function checkSet(project: Project, set: MatchSet, number: number, rules: Rules, warnings: RuleWarning[]) {
  const walked = scoreSet(set)
  const rallyNumbers = new Map(set.rallies.map((rally, index) => [rally.id, index + 1]))
  const warn: Warn = (code, rallyId, team, text) => {
    const rally = rallyId ? rallyNumbers.get(rallyId) : undefined
    const where = rally ? `${set.name}, rally ${rally}` : set.name
    warnings.push({ code, setId: set.id, rallyId, team, message: `${where}: ${text}` })
  }

  const limit = rules.substitutionsPerSet
  const used = { home: 0, away: 0 }
  const partners = new Map<string, string>()
  for (const event of walked.lineupEvents) {
    if (event.kind !== 'substitution') continue
    const { team, playerIn, playerOut, rallyId } = event
    used[team] += 1
    if (limit !== undefined && used[team] > limit) {
      warn('excessSubstitution', rallyId, team, `${project[team].name} made substitution ${used[team]}. The limit is ${limit} per set.`)
    }
    const partner = partners.get(`${team}:${playerIn}`)
    if (rules.reentryOnlyForReplacedPlayer && partner !== undefined && partner !== playerOut) {
      warn('illegalReentry', rallyId, team, `${playerName(project, team, playerIn)} came back in for ${playerName(project, team, playerOut)}. These rules only allow a return for ${playerName(project, team, partner)}.`)
    }
    partners.set(`${team}:${playerIn}`, playerOut)
    partners.set(`${team}:${playerOut}`, playerIn)
  }

  checkLibero(project, set, walked, rules, warn)
  checkScore(set, number, walked, rules, warn)
}

function checkLibero(project: Project, set: MatchSet, walked: ScoreState, rules: Rules, warn: Warn) {
  const liberos = new Map<Side, { playerId: string; slot: number; warned: Set<string> }>()
  set.rallies.forEach((rally, index) => {
    const row = walked.rows[index]!
    for (const event of walked.lineupEvents) {
      if (event.rallyId !== rally.id) continue
      if (event.kind === 'libero') liberos.set(event.team, { playerId: event.playerIn, slot: event.slot, warned: new Set() })
      else if (event.kind === 'liberoReturn') liberos.delete(event.team)
    }
    if (!rally.confirmed) return
    for (const team of SIDES) {
      const libero = liberos.get(team)
      if (!libero) continue
      const rotation = team === 'home' ? row.homeRotation : row.awayRotation
      const front = [1, 2, 3].map((step) => ((rotation + step - 1) % 6) + 1)
      const player = playerName(project, team, libero.playerId)
      if (rules.liberoBackRowOnly && front.includes(libero.slot) && !libero.warned.has('front')) {
        libero.warned.add('front')
        warn('liberoFrontRow', rally.id, team, `the libero ${player} is in the front row.`)
      }
      if (rules.liberoMayServe === false && row.server === team && row.serverPlayerId === libero.playerId && !libero.warned.has('serve')) {
        libero.warned.add('serve')
        warn('liberoServe', rally.id, team, `the libero ${player} is due to serve.`)
      }
    }
  })
}

function checkScore(set: MatchSet, number: number, walked: ScoreState, rules: Rules, warn: Warn) {
  const target = number === rules.setsInMatch ? rules.pointsToWinDecidingSet : rules.pointsToWinSet
  const { winBy, pointCap } = rules
  const over = (home: number, away: number) => {
    const top = Math.max(home, away)
    const lead = Math.abs(home - away)
    if (pointCap !== undefined && top >= pointCap && lead > 0) return true
    return target !== undefined && winBy !== undefined && top >= target && lead >= winBy
  }

  const late = set.rallies.findIndex((rally, index) => {
    const row = walked.rows[index]!
    return rally.confirmed && (rally.winner === 'home' || rally.winner === 'away') && over(row.homeScore, row.awayScore)
  })
  if (late >= 0) {
    const row = walked.rows[late]!
    warn('playAfterSetWon', row.rallyId, null, `play continued after the set was won at ${row.homeScore} to ${row.awayScore}.`)
  }
  const { homeScore, awayScore } = walked
  const reached = over(homeScore, awayScore) || (target !== undefined && winBy === undefined && Math.max(homeScore, awayScore) >= target)
  if (set.complete && target !== undefined && !reached) {
    warn('setEndedEarly', null, null, `the set is marked complete at ${homeScore} to ${awayScore}. That is not a winning score.`)
  }
}
