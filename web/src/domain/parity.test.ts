/// <reference types="node" />
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import { describe, expect, it } from 'vitest'
import { ProjectSchema, type Project, type Side } from '../schema.ts'
import { matchStats, type StatsQuery } from './matchStats.ts'
import { ruleWarnings } from './rules.ts'
import { scoreSet } from './score.ts'
import { teamPointsConceded, verifiedStats } from './stats.ts'

// The TypeScript half of fixtures/test_parity.py. Both read the same projects and the output Python produced.
type Row = Record<string, unknown>
type Slice = { players: Row[]; teams: Row[] }
type Expected = {
  name: string
  walks: Array<Record<string, unknown>>
  playerKeys: string[]
  teamKeys: string[]
  stats: Array<{ query: StatsQuery; result: Slice & Row & { rotationRows?: Array<Slice & { rotation: number }> } }>
  verified: Row[]
  teamPointsConceded: Record<string, Record<Side, number>>
  warnings: unknown[]
}
type Hand = Record<string, {
  scores: Record<string, [number, number]>
  warnings: Array<[string, string, string | null]>
  teams: Record<string, Row>
  players: Record<string, Row>
}>

const load = <T>(name: string): T => JSON.parse(readFileSync(join(process.cwd(), '..', 'fixtures', 'parity', name), 'utf8')) as T
const projects = load<unknown[]>('projects.json').map((item) => ProjectSchema.parse(item) as Project)
const expected = load<Expected[]>('expected.json')
const hand = load<Hand>('hand.json')

// Breakdown lists that only the Python scorer builds. The web report does not compute them.
const PYTHON_ONLY = ['attackByPhase', 'attackByRotation', 'serveByType', 'receptionByGrade', 'setByRotation', 'setByPassGrade', 'blockByFrontRow', 'pointsByCause', 'pointsByRotation']

function sparse(row: object): Row {
  return Object.fromEntries(Object.entries(row).filter(([, value]) =>
    value !== null && value !== 0 && value !== '0.000' && !(Array.isArray(value) && value.length === 0)))
}

function without(row: Row): Row {
  return Object.fromEntries(Object.entries(row).filter(([key]) => !PYTHON_ONLY.includes(key)))
}

function compare(actual: { players: object[]; teams: object[] }, wanted: Slice, label: string) {
  expect(actual.players.map(sparse), `${label} players`).toEqual(wanted.players)
  expect(actual.teams.map(sparse), `${label} teams`).toEqual(wanted.teams.map(without))
}

describe.each(projects.map((project, index) => ({ project, want: expected[index]! })))('parity: $want.name', ({ project, want }) => {
  it('walks every set the same way', () => {
    expect(project.sets.map((set) => scoreSet(set))).toEqual(want.walks)
  })

  it('computes the same match stats', () => {
    for (const { query, result } of want.stats) {
      const actual = matchStats(project, query)
      expect([actual.partial, actual.rubricVersion, actual.rotationTeam, actual.rotation]).toEqual([result.partial, result.rubricVersion, result.rotationTeam, result.rotation])
      compare(actual, result, JSON.stringify(query))
      result.rotationRows?.forEach((row, index) => compare(actual.rotationRows[index]!, row, `rotation ${row.rotation}`))
    }
    const full = matchStats(project)
    expect(Object.keys(full.players[0]!).sort()).toEqual([...want.playerKeys].sort())
    expect(Object.keys(full.teams[0]!).sort()).toEqual(want.teamKeys.filter((key) => !PYTHON_ONLY.includes(key)).sort())
  })

  it('computes the same verified totals and rules warnings', () => {
    expect(verifiedStats(project)).toEqual(want.verified)
    expect(Object.fromEntries(project.sets.map((set) => [set.id, teamPointsConceded(set)]))).toEqual(want.teamPointsConceded)
    expect(ruleWarnings(project)).toEqual(want.warnings)
  })

  it('matches the numbers worked out by hand', () => {
    const numbers = hand[want.name]!
    expect(Object.fromEntries(project.sets.map((set) => [set.id, [scoreSet(set).homeScore, scoreSet(set).awayScore]]))).toEqual(numbers.scores)
    expect(ruleWarnings(project).map((row) => [row.code, row.setId, row.rallyId])).toEqual(numbers.warnings)
    const stats = matchStats(project)
    for (const row of stats.teams) expect(row).toMatchObject(numbers.teams[row.team]!)
    for (const [key, values] of Object.entries(numbers.players)) {
      const [team, playerId] = key.split(':')
      expect(stats.players.find((row) => row.team === team && (row.playerId ?? '') === playerId), key).toMatchObject(values)
    }
  })
})
