import type { Contact, MatchSet, Project, Rally, Side } from '../schema.ts'
import { otherSide, referenceRotation, scoreSet, servingPlayerId, type WalkRow } from './score.ts'

export type StatsQuery = {
  setId?: string
  rotationTeam?: Side
  rotation?: number
}

export type PlayerStatRow = {
  team: Side
  playerId: string | null
  attackAttempts: number
  attackKills: number
  attackErrors: number
  attackPlays: number
  attackUnknown: number
  attackKillRate: number | null
  attackHittingPct: number | null
  attackKillRateDisplay: string | null
  attackHittingPctDisplay: string | null
  serveAttempts: number
  serveAces: number
  serveErrors: number
  servePlays: number
  serveUnknown: number
  serveInRate: number | null
  serveInRateDisplay: string | null
  serveRun: number
  receptionAttempts: number
  receptionErrors: number
  receptionGraded: number
  receptionUnknownGrade: number
  receptionGrade0: number
  receptionGrade1: number
  receptionGrade2: number
  receptionGrade3: number
  receptionPositive: number
  receptionPositiveRate: number | null
  receptionAverageGrade: number | null
  receptionPositiveRateDisplay: string | null
  receptionAverageGradeDisplay: string | null
  setAttempts: number
  setAssists: number
  setErrors: number
  setPlays: number
  digs: number
  controlledDigs: number
  digMisses: number
  digOpportunities: number
  digOpportunityDigs: number
  digUnknownOpportunities: number
  digDisputed: number
  digSuccessRate: number | null
  digSuccessRateDisplay: string | null
  blockSolos: number
  blockAssists: number
  blockTouches: number
  blockDeflections: number
  blockErrors: number
  blockShares: number
  blockSharesDisplay: string
  pointsConceded: number
  rallyIds: string[]
  attackRallyIds: string[]
  serveRallyIds: string[]
  receptionRallyIds: string[]
  setRallyIds: string[]
  digRallyIds: string[]
  blockRallyIds: string[]
}

export type TeamStatRow = Omit<PlayerStatRow, 'playerId' | 'serveRun'> & {
  team: Side
  pointsScored: number
  sideOutAttempts: number
  sideOuts: number
  sideOutRate: number | null
  sideOutRateDisplay: string | null
  breakPointAttempts: number
  breakPoints: number
  breakPointRate: number | null
  breakPointRateDisplay: string | null
  firstAttackReceptions: number
  firstAttackKills: number
  firstAttackNoAttack: number
  firstAttackConversion: number | null
  firstAttackConversionDisplay: string | null
  transitionAttempts: number
  transitionKills: number
  transitionKillRate: number | null
  transitionKillRateDisplay: string | null
  transitionKillsAfterDig: number
  concededOpponentKills: number
  concededAces: number
  concededScoringBlocks: number
  concededOtherErrors: number
  defensiveOpportunities: number
  defensiveDigs: number
  defensiveSuccessRate: number | null
  defensiveSuccessRateDisplay: string | null
  defensiveDisputed: number
  defensiveUnassigned: number
  unknownHitterKills: number
  unreviewedRallies: number
  unknownContacts: number
  opponentReceptionGraded: number
  opponentReceptionAverageGrade: number | null
  opponentReceptionAverageGradeDisplay: string | null
  homeSetters: number[]
  awaySetters: number[]
}

export type RotationStatsRow = {
  rotation: number
  players: PlayerStatRow[]
  teams: TeamStatRow[]
}

export type MatchStats = {
  players: PlayerStatRow[]
  teams: TeamStatRow[]
  partial: boolean
  rubricVersion: string
  rotationTeam: Side
  rotation: number | null
  rotationRows: RotationStatsRow[]
}

type MutablePlayer = PlayerStatRow & {
  receptionGradeSum: number
  _serveStreak: number
  _unknown: boolean
}

type MutableTeam = TeamStatRow & {
  receptionGradeSum: number
  opponentReceptionGradeSum: number
}

const CAUSES = new Set([
  'kill',
  'ace',
  'block',
  'attackError',
  'serveError',
  'receptionError',
  'blockError',
  'otherError',
  'unknown',
])

function addId(bucket: string[], rallyId: string) {
  if (!bucket.includes(rallyId)) {
    bucket.push(rallyId)
  }
}

function rate(numerator: number, denominator: number): number | null {
  return denominator ? numerator / denominator : null
}

function halfUp(value: number, places = 3): string {
  const factor = 10 ** places
  const rounded = Math.round((value + Number.EPSILON) * factor) / factor
  return rounded.toFixed(places)
}

function displayRate(numerator: number, denominator: number): string | null {
  return denominator ? halfUp(numerator / denominator) : null
}

function displayHitting(kills: number, errors: number, attempts: number): string | null {
  if (!attempts) {
    return null
  }
  const text = halfUp((kills - errors) / attempts)
  if (text.startsWith('0')) {
    return text.slice(1)
  }
  if (text.startsWith('-0')) {
    return `-${text.slice(2)}`
  }
  return text
}

function displayAverage(total: number, count: number): string | null {
  return count ? halfUp(total / count) : null
}

function gradeOf(contact: Contact): number | null {
  const value = contact.grade
  if (value === '0' || value === '1' || value === '2' || value === '3') {
    return Number(value)
  }
  return null
}

function blankPlayer(team: Side, playerId: string | null): MutablePlayer {
  return {
    team,
    playerId,
    attackAttempts: 0,
    attackKills: 0,
    attackErrors: 0,
    attackPlays: 0,
    attackUnknown: 0,
    attackKillRate: null,
    attackHittingPct: null,
    attackKillRateDisplay: null,
    attackHittingPctDisplay: null,
    serveAttempts: 0,
    serveAces: 0,
    serveErrors: 0,
    servePlays: 0,
    serveUnknown: 0,
    serveInRate: null,
    serveInRateDisplay: null,
    serveRun: 0,
    receptionAttempts: 0,
    receptionErrors: 0,
    receptionGraded: 0,
    receptionUnknownGrade: 0,
    receptionGrade0: 0,
    receptionGrade1: 0,
    receptionGrade2: 0,
    receptionGrade3: 0,
    receptionPositive: 0,
    receptionPositiveRate: null,
    receptionAverageGrade: null,
    receptionPositiveRateDisplay: null,
    receptionAverageGradeDisplay: null,
    setAttempts: 0,
    setAssists: 0,
    setErrors: 0,
    setPlays: 0,
    digs: 0,
    controlledDigs: 0,
    digMisses: 0,
    digOpportunities: 0,
    digOpportunityDigs: 0,
    digUnknownOpportunities: 0,
    digDisputed: 0,
    digSuccessRate: null,
    digSuccessRateDisplay: null,
    blockSolos: 0,
    blockAssists: 0,
    blockTouches: 0,
    blockDeflections: 0,
    blockErrors: 0,
    blockShares: 0,
    blockSharesDisplay: '0.000',
    pointsConceded: 0,
    rallyIds: [],
    attackRallyIds: [],
    serveRallyIds: [],
    receptionRallyIds: [],
    setRallyIds: [],
    digRallyIds: [],
    blockRallyIds: [],
    receptionGradeSum: 0,
    _serveStreak: 0,
    _unknown: false,
  }
}

function blankTeam(team: Side): MutableTeam {
  const base = blankPlayer(team, null)
  return {
    ...base,
    team,
    pointsScored: 0,
    sideOutAttempts: 0,
    sideOuts: 0,
    sideOutRate: null,
    sideOutRateDisplay: null,
    breakPointAttempts: 0,
    breakPoints: 0,
    breakPointRate: null,
    breakPointRateDisplay: null,
    firstAttackReceptions: 0,
    firstAttackKills: 0,
    firstAttackNoAttack: 0,
    firstAttackConversion: null,
    firstAttackConversionDisplay: null,
    transitionAttempts: 0,
    transitionKills: 0,
    transitionKillRate: null,
    transitionKillRateDisplay: null,
    transitionKillsAfterDig: 0,
    concededOpponentKills: 0,
    concededAces: 0,
    concededScoringBlocks: 0,
    concededOtherErrors: 0,
    defensiveOpportunities: 0,
    defensiveDigs: 0,
    defensiveSuccessRate: null,
    defensiveSuccessRateDisplay: null,
    defensiveDisputed: 0,
    defensiveUnassigned: 0,
    unknownHitterKills: 0,
    unreviewedRallies: 0,
    unknownContacts: 0,
    opponentReceptionGraded: 0,
    opponentReceptionAverageGrade: null,
    opponentReceptionAverageGradeDisplay: null,
    homeSetters: [],
    awaySetters: [],
    opponentReceptionGradeSum: 0,
  }
}

function playerKey(team: Side, playerId: string | null): string {
  return `${team}:${playerId ?? ''}`
}

function finishSkillRates(row: MutablePlayer | MutableTeam) {
  row.attackKillRate = rate(row.attackKills, row.attackAttempts)
  row.attackHittingPct = row.attackAttempts ? (row.attackKills - row.attackErrors) / row.attackAttempts : null
  row.attackKillRateDisplay = displayRate(row.attackKills, row.attackAttempts)
  row.attackHittingPctDisplay = displayHitting(row.attackKills, row.attackErrors, row.attackAttempts)
  const decidedServes = row.serveAttempts - row.serveUnknown
  row.serveInRate = rate(decidedServes - row.serveErrors, decidedServes)
  row.serveInRateDisplay = displayRate(decidedServes - row.serveErrors, decidedServes)
  row.receptionPositiveRate = rate(row.receptionPositive, row.receptionGraded)
  row.receptionAverageGrade = rate(row.receptionGradeSum, row.receptionGraded)
  row.receptionPositiveRateDisplay = displayRate(row.receptionPositive, row.receptionGraded)
  row.receptionAverageGradeDisplay = displayAverage(row.receptionGradeSum, row.receptionGraded)
  row.digSuccessRate = rate(row.digOpportunityDigs, row.digOpportunities)
  row.digSuccessRateDisplay = displayRate(row.digOpportunityDigs, row.digOpportunities)
  row.blockShares = row.blockSolos + row.blockAssists / 2
  row.blockSharesDisplay = halfUp(row.blockShares)
}

function finishPlayer(row: MutablePlayer): PlayerStatRow {
  const item = { ...row }
  finishSkillRates(item)
  const { receptionGradeSum: _gradeSum, _serveStreak, _unknown, ...rest } = item
  void _gradeSum
  void _serveStreak
  void _unknown
  return rest
}

function finishTeam(row: MutableTeam): TeamStatRow {
  const item = { ...row }
  finishSkillRates(item)
  item.sideOutRate = rate(item.sideOuts, item.sideOutAttempts)
  item.sideOutRateDisplay = displayRate(item.sideOuts, item.sideOutAttempts)
  item.breakPointRate = rate(item.breakPoints, item.breakPointAttempts)
  item.breakPointRateDisplay = displayRate(item.breakPoints, item.breakPointAttempts)
  item.firstAttackConversion = rate(item.firstAttackKills, item.firstAttackReceptions)
  item.firstAttackConversionDisplay = displayRate(item.firstAttackKills, item.firstAttackReceptions)
  item.transitionKillRate = rate(item.transitionKills, item.transitionAttempts)
  item.transitionKillRateDisplay = displayRate(item.transitionKills, item.transitionAttempts)
  item.defensiveSuccessRate = rate(item.defensiveDigs, item.defensiveOpportunities)
  item.defensiveSuccessRateDisplay = displayRate(item.defensiveDigs, item.defensiveOpportunities)
  item.opponentReceptionAverageGrade = rate(item.opponentReceptionGradeSum, item.opponentReceptionGraded)
  item.opponentReceptionAverageGradeDisplay = displayAverage(item.opponentReceptionGradeSum, item.opponentReceptionGraded)
  const finished = { ...item } as TeamStatRow & {
    playerId?: string | null
    serveRun?: number
    receptionGradeSum?: number
    opponentReceptionGradeSum?: number
    _serveStreak?: number
    _unknown?: boolean
  }
  delete finished.playerId
  delete finished.serveRun
  delete finished.receptionGradeSum
  delete finished.opponentReceptionGradeSum
  delete finished._serveStreak
  delete finished._unknown
  return finished
}

const ERROR_SKILLS: Record<string, Contact['skill']> = {
  attackError: 'attack',
  serveError: 'serve',
  receptionError: 'reception',
  blockError: 'block',
}

// Code point order, as Python sorts contact ids.
function inOrder(rally: Rally): Contact[] {
  return [...rally.contacts].sort((a, b) => a.time - b.time || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0))
}

/**
 * The one point cause and, when a stored error ended the rally, that contact.
 * A stored cause wins. Without one, the last contact decides, and successive faults count only the first.
 */
export function terminalPoint(rally: Rally, loser: Side): { cause: string; fault: Contact | null } {
  const contacts = inOrder(rally)
  if (rally.cause && CAUSES.has(rally.cause)) {
    return { cause: rally.cause, fault: faultForCause(contacts, loser, rally.cause) }
  }
  if (!contacts.length) return { cause: 'unknown', fault: null }
  let start = contacts.length
  while (start && contacts[start - 1]!.team === loser && outcomeOf(contacts[start - 1]!) === 'error') start -= 1
  if (start === contacts.length) return { cause: causeOf(contacts.at(-1)!), fault: null }
  if (start) {
    const before = contacts[start - 1]!
    const earned = causeOf(before)
    if (before.team !== loser && (earned === 'kill' || earned === 'ace' || earned === 'block')) return { cause: earned, fault: null }
  }
  return { cause: causeOf(contacts[start]!), fault: contacts[start]! }
}

function faultForCause(contacts: Contact[], loser: Side, cause: string): Contact | null {
  const skill = ERROR_SKILLS[cause]
  if (!skill && cause !== 'otherError') return null
  const named = Object.values(ERROR_SKILLS)
  return contacts.findLast((contact) => {
    if (contact.team !== loser) return false
    if (!skill) return !named.includes(contact.skill) && outcomeOf(contact) === 'error'
    return contact.skill === skill && (
      outcomeOf(contact) === 'error' ||
      (skill === 'block' && contact.blockCredit === 'error') ||
      (skill === 'reception' && gradeOf(contact) === 0)
    )
  }) ?? null
}

function outcomeOf(contact: Contact): string {
  return contact.outcome.toLowerCase()
}

function causeOf(contact: Contact): string {
  const outcome = outcomeOf(contact)
  if (contact.skill === 'attack' && outcome === 'kill') return 'kill'
  if (contact.skill === 'serve' && outcome === 'ace') return 'ace'
  if (contact.skill === 'block' && outcome === 'kill') return 'block'
  if (outcome === 'error') return Object.keys(ERROR_SKILLS).find((key) => ERROR_SKILLS[key] === contact.skill) ?? 'otherError'
  return 'unknown'
}

function setsInScope(project: Project, setId?: string): MatchSet[] {
  return project.sets.filter((set) => !setId || set.id === setId)
}

function rowFor(set: MatchSet, rallyId: string): WalkRow | undefined {
  return scoreSet(set).rows.find((row) => row.rallyId === rallyId)
}

function inRotation(row: WalkRow | undefined, rotationTeam: Side, rotation?: number): boolean {
  if (!rotation) {
    return true
  }
  if (!row) {
    return false
  }
  return referenceRotation(row, rotationTeam) === rotation
}

function ensurePlayer(players: Map<string, MutablePlayer>, team: Side, playerId: string | null): MutablePlayer {
  const key = playerKey(team, playerId)
  const existing = players.get(key)
  if (existing) {
    if (playerId === null) {
      existing._unknown = true
    }
    return existing
  }
  const created = blankPlayer(team, playerId)
  if (playerId === null) {
    created._unknown = true
  }
  players.set(key, created)
  return created
}

function countAttack(contact: Contact, player: MutablePlayer, team: MutableTeam, rallyId: string) {
  const outcome = contact.outcome.toLowerCase()
  for (const row of [player, team]) {
    row.attackAttempts += 1
    if (outcome === 'kill') row.attackKills += 1
    else if (outcome === 'error') row.attackErrors += 1
    else if (outcome === 'play') row.attackPlays += 1
    else row.attackUnknown += 1
    addId(row.attackRallyIds, rallyId)
  }
  if (contact.playerId === null && outcome === 'kill') {
    team.unknownHitterKills += 1
  }
  if (contact.phase === 'transition') {
    team.transitionAttempts += 1
    if (outcome === 'kill') {
      team.transitionKills += 1
    }
  }
}

function countServe(contact: Contact, later: Contact[], player: MutablePlayer, team: MutableTeam, rallyId: string) {
  const outcome = contact.outcome.toLowerCase()
  for (const row of [player, team]) {
    row.serveAttempts += 1
    if (outcome === 'ace') row.serveAces += 1
    else if (outcome === 'error') row.serveErrors += 1
    else if (outcome === 'play') row.servePlays += 1
    else row.serveUnknown += 1
    addId(row.serveRallyIds, rallyId)
  }
  for (const next of later) {
    if (next.skill === 'reception' && next.team !== contact.team) {
      const grade = gradeOf(next)
      if (grade !== null) {
        team.opponentReceptionGraded += 1
        team.opponentReceptionGradeSum += grade
      }
      break
    }
  }
}

function countReception(contact: Contact, player: MutablePlayer, team: MutableTeam, rallyId: string) {
  const outcome = contact.outcome.toLowerCase()
  let grade = gradeOf(contact)
  if (outcome === 'error' && grade === null) {
    grade = 0
  }
  for (const row of [player, team]) {
    row.receptionAttempts += 1
    if (outcome === 'error' || grade === 0) {
      row.receptionErrors += 1
    }
    if (grade === null) {
      row.receptionUnknownGrade += 1
    } else {
      row.receptionGraded += 1
      row.receptionGradeSum += grade
      if (grade === 0) row.receptionGrade0 += 1
      if (grade === 1) row.receptionGrade1 += 1
      if (grade === 2) row.receptionGrade2 += 1
      if (grade === 3) row.receptionGrade3 += 1
      if (grade >= 2) row.receptionPositive += 1
    }
    addId(row.receptionRallyIds, rallyId)
  }
}

function countSet(contact: Contact, player: MutablePlayer, team: MutableTeam, rallyId: string) {
  const outcome = contact.outcome.toLowerCase()
  for (const row of [player, team]) {
    row.setAttempts += 1
    if (contact.assist === true) row.setAssists += 1
    if (outcome === 'error') row.setErrors += 1
    else if (outcome === 'play') row.setPlays += 1
    addId(row.setRallyIds, rallyId)
  }
}

function countDig(contact: Contact, player: MutablePlayer, team: MutableTeam, rallyId: string): boolean {
  const outcome = contact.outcome.toLowerCase()
  const disputed = contact.disputed === true
  const success = outcome === 'dig' || outcome === 'play' || contact.controlled === true
  const miss = outcome === 'error' || outcome === 'miss'
  for (const row of [player, team]) {
    if (success) {
      row.digs += 1
      if (contact.controlled === true) row.controlledDigs += 1
    }
    if (miss) row.digMisses += 1
    if (disputed) row.digDisputed += 1
    else if (contact.opportunity === true) {
      row.digOpportunities += 1
      if (success) row.digOpportunityDigs += 1
    } else if (contact.opportunity !== false && !success && !miss) row.digUnknownOpportunities += 1
    addId(row.digRallyIds, rallyId)
  }
  if (disputed) team.defensiveDisputed += 1
  else if (contact.opportunity === true) {
    team.defensiveOpportunities += 1
    if (success) team.defensiveDigs += 1
  } else if (contact.playerId === null && contact.opportunity !== false) {
    team.defensiveUnassigned += 1
  } else if (contact.opportunity == null && !success && !miss) {
    team.defensiveUnassigned += 1
  }
  return success && !disputed
}

function countBlock(contact: Contact, player: MutablePlayer, team: MutableTeam, rallyId: string) {
  const credit = contact.blockCredit
  const outcome = contact.outcome.toLowerCase()
  for (const row of [player, team]) {
    if (credit === 'solo') row.blockSolos += 1
    else if (credit === 'assist') row.blockAssists += 1
    else if (credit === 'touch') row.blockTouches += 1
    else if (credit === 'deflection') row.blockDeflections += 1
    else if (credit === 'error' || outcome === 'error') row.blockErrors += 1
    addId(row.blockRallyIds, rallyId)
  }
}

function firstAttacks(contacts: Contact[], receiver: Side, team: MutableTeam) {
  for (let index = 0; index < contacts.length; index += 1) {
    const contact = contacts[index]
    if (!contact || contact.team !== receiver || contact.skill !== 'reception') {
      continue
    }
    let attack: Contact | null = null
    for (const later of contacts.slice(index + 1)) {
      if (later.team === receiver && later.skill === 'reception') break
      if (later.team === receiver && later.skill === 'attack') {
        attack = later
        break
      }
    }
    if (!attack) {
      team.firstAttackNoAttack += 1
      continue
    }
    team.firstAttackReceptions += 1
    if (attack.outcome.toLowerCase() === 'kill') {
      team.firstAttackKills += 1
    }
  }
}

function serveRun(contacts: Contact[], state: WalkRow | undefined, winner: Side, server: Side, players: Map<string, MutablePlayer>) {
  let serverId = state?.serverPlayerId ?? null
  if (!serverId && state) {
    const lineup = server === 'home' ? state.homeLineup : state.awayLineup
    const rotation = server === 'home' ? state.homeRotation : state.awayRotation
    serverId = servingPlayerId(lineup, rotation)
  }
  if (!serverId) {
    serverId = contacts.find((contact) => contact.skill === 'serve' && contact.team === server)?.playerId ?? null
  }
  if (!serverId) {
    return
  }
  const player = ensurePlayer(players, server, serverId)
  if (winner === server) {
    player._serveStreak += 1
    if (player._serveStreak > player.serveRun) {
      player.serveRun = player._serveStreak
    }
  } else {
    player._serveStreak = 0
  }
}

function scoreRally(
  rally: Rally,
  state: WalkRow | undefined,
  winner: Side,
  players: Map<string, MutablePlayer>,
  teams: Record<Side, MutableTeam>,
) {
  const server = state?.server ?? 'home'
  const receiver = otherSide(server)
  const loser = otherSide(winner)
  const { cause, fault } = terminalPoint(rally, loser)
  teams[winner].pointsScored += 1
  teams[loser].pointsConceded += 1
  addId(teams[winner].rallyIds, rally.id)
  addId(teams[loser].rallyIds, rally.id)
  if (winner === receiver) teams[receiver].sideOuts += 1
  teams[receiver].sideOutAttempts += 1
  if (winner === server) teams[server].breakPoints += 1
  teams[server].breakPointAttempts += 1
  if (cause === 'kill') teams[loser].concededOpponentKills += 1
  else if (cause === 'ace') teams[loser].concededAces += 1
  else if (cause === 'block') teams[loser].concededScoringBlocks += 1
  else teams[loser].concededOtherErrors += 1

  const contacts = inOrder(rally)
  serveRun(contacts, state, winner, server, players)
  firstAttacks(contacts, receiver, teams[receiver])
  const teamHadDig = { home: false, away: false }

  contacts.forEach((contact, index) => {
    const player = ensurePlayer(players, contact.team, contact.playerId)
    const team = teams[contact.team]
    if (contact.playerId === null) {
      team.unknownContacts += 1
    }
    addId(player.rallyIds, rally.id)
    if (contact.skill === 'attack') countAttack(contact, player, team, rally.id)
    else if (contact.skill === 'serve') countServe(contact, contacts.slice(index + 1), player, team, rally.id)
    else if (contact.skill === 'reception') countReception(contact, player, team, rally.id)
    else if (contact.skill === 'set') countSet(contact, player, team, rally.id)
    else if (contact.skill === 'dig') {
      if (countDig(contact, player, team, rally.id)) teamHadDig[contact.team] = true
    } else if (contact.skill === 'block') countBlock(contact, player, team, rally.id)
    if (contact === fault) {
      player.pointsConceded += 1
    }
  })

  for (const side of ['home', 'away'] as Side[]) {
    if (!teamHadDig[side]) continue
    for (const contact of contacts) {
      if (contact.team === side && contact.skill === 'attack' && contact.phase === 'transition' && contact.outcome.toLowerCase() === 'kill') {
        teams[side].transitionKillsAfterDig += 1
      }
    }
  }
}

function collect(project: Project, query: StatsQuery): { players: PlayerStatRow[]; teams: TeamStatRow[]; partial: boolean } {
  const rotationTeam = query.rotationTeam ?? 'home'
  const sets = setsInScope(project, query.setId)
  const players = new Map<string, MutablePlayer>()
  for (const team of ['home', 'away'] as Side[]) {
    const roster = team === 'home' ? project.home.players : project.away.players
    for (const person of roster) {
      players.set(playerKey(team, person.id), blankPlayer(team, person.id))
    }
  }
  const teams = { home: blankTeam('home'), away: blankTeam('away') }
  const partial = Boolean(query.setId && sets.length === 0) || sets.some((set) =>
    !set.complete || set.rallies.some((rally) => !rally.confirmed || (rally.winner !== 'home' && rally.winner !== 'away' && rally.winner !== 'replay')))

  for (const set of sets) {
    if (set.homeSetters?.length) teams.home.homeSetters = [...set.homeSetters]
    if (set.awaySetters?.length) teams.away.awaySetters = [...set.awaySetters]
    for (const rally of set.rallies) {
      const state = rowFor(set, rally.id)
      if (!inRotation(state, rotationTeam, query.rotation)) {
        continue
      }
      if (!rally.confirmed) {
        teams.home.unreviewedRallies += 1
        teams.away.unreviewedRallies += 1
        continue
      }
      if (rally.winner !== 'home' && rally.winner !== 'away') {
        continue
      }
      scoreRally(rally, state, rally.winner, players, teams)
    }
  }

  const playerRows: PlayerStatRow[] = []
  const listed = new Set<string>()
  for (const team of ['home', 'away'] as Side[]) {
    const roster = team === 'home' ? project.home.players : project.away.players
    for (const person of roster) {
      const row = players.get(playerKey(team, person.id))
      if (row) playerRows.push(finishPlayer(row))
      listed.add(playerKey(team, person.id))
    }
    const unknown = players.get(playerKey(team, null))
    if (unknown?._unknown) {
      playerRows.push(finishPlayer(unknown))
    }
  }

  // Contacts can name a player who has since left the roster. Keep their totals.
  const extras = [...players.values()].filter((row) => row.playerId !== null && !listed.has(playerKey(row.team, row.playerId)))
  extras.sort((a, b) => {
    const left = `${a.team}:${a.playerId}`
    const right = `${b.team}:${b.playerId}`
    return left < right ? -1 : left > right ? 1 : 0
  })
  playerRows.push(...extras.map(finishPlayer))

  return {
    players: playerRows,
    teams: [finishTeam(teams.home), finishTeam(teams.away)],
    partial,
  }
}

export function matchStats(project: Project, query: StatsQuery = {}): MatchStats {
  const rotationTeam = query.rotationTeam ?? 'home'
  const rotation = query.rotation && query.rotation >= 1 && query.rotation <= 6 ? query.rotation : undefined
  const current = collect(project, { ...query, rotationTeam, rotation })
  const rubric = project.rubricVersion || 'club-1'
  const rotationRows = [1, 2, 3, 4, 5, 6].map((value) => {
    const slice = collect(project, { setId: query.setId, rotationTeam, rotation: value })
    return { rotation: value, players: slice.players, teams: slice.teams }
  })
  return {
    players: current.players,
    teams: current.teams,
    partial: current.partial,
    rubricVersion: rubric,
    rotationTeam,
    rotation: rotation ?? null,
    rotationRows,
  }
}

export function contributingRallyIds(row: { rallyIds?: string[] } | null | undefined): string[] {
  return row?.rallyIds ?? []
}

export function showRate(display: string | null | undefined, value?: number | null): string {
  if (display) {
    return display
  }
  if (value === null || value === undefined) {
    return 'unavailable'
  }
  return String(value)
}
