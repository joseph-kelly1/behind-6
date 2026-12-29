import { describe, expect, it } from 'vitest'
import { cloneSample } from '../sample.ts'
import type { Contact, Project, Rally, Side, Skill } from '../schema.ts'
import { matchStats } from './matchStats.ts'
import { verifiedStats } from './stats.ts'

function contact(id: string, time: number, team: Side, playerId: string, skill: Skill, outcome: string, extra: Partial<Contact> = {}): Contact {
  return { id, time, team, playerId, skill, outcome, grade: '', phase: '', origin: null, end: null, nextId: null, ...extra }
}

function oneRally(winner: Side, contacts: Contact[], extra: Partial<Rally> = {}): Project {
  const project = cloneSample()
  const set = project.sets[0]!
  set.rallies = [{ id: 'r1', start: 1, end: 4, winner, confirmed: true, contacts, ...extra }]
  set.changes = []
  project.sets = [set]
  return project
}

const conceded = (project: Project) =>
  matchStats(project).players.filter((row) => row.pointsConceded).map((row) => [row.playerId, row.pointsConceded])

describe('dig success', () => {
  it('counts only undisputed digs on assigned opportunities', () => {
    const stats = matchStats(oneRally('home', [
      contact('c1', 1.1, 'home', 'h2', 'dig', 'dig', { opportunity: true }),
      contact('c2', 1.2, 'home', 'h2', 'dig', 'dig'),
      contact('c3', 1.3, 'home', 'h2', 'dig', 'dig', { opportunity: true, disputed: true }),
    ]))
    for (const row of [stats.players.find((item) => item.playerId === 'h2')!, stats.teams[0]!]) {
      expect(row).toMatchObject({ digs: 3, digOpportunities: 1, digOpportunityDigs: 1, digSuccessRate: 1, digSuccessRateDisplay: '1.000' })
    }
  })
})

describe('terminal point cause', () => {
  const twoErrors = [contact('c1', 1.1, 'home', 'h1', 'serve', 'error'), contact('c2', 1.2, 'home', 'h2', 'attack', 'error')]

  it('concedes one point to the first of two successive faults', () => {
    expect(conceded(oneRally('away', twoErrors))).toEqual([['h1', 1]])
    const stats = verifiedStats(oneRally('away', twoErrors))
    expect(stats.filter((row) => row.pointsConceded).map((row) => [row.playerId, row.pointsConceded])).toEqual([['h1', 1]])
  })

  it('follows a stored cause', () => {
    const contacts = [contact('c1', 1.1, 'home', 'h1', 'reception', 'error'), contact('c2', 1.2, 'home', 'h2', 'attack', 'error')]
    expect(conceded(oneRally('away', contacts, { cause: 'attackError' }))).toEqual([['h2', 1]])
    expect(conceded(oneRally('away', contacts, { cause: 'receptionError' }))).toEqual([['h1', 1]])
    expect(conceded(oneRally('away', contacts, { cause: 'kill' }))).toEqual([])
  })

  it('charges an ace to the serve, not to the receiver', () => {
    const contacts = [contact('c1', 1.1, 'away', 'a1', 'serve', 'ace'), contact('c2', 1.2, 'home', 'h2', 'reception', 'error')]
    for (const extra of [{}, { cause: 'ace' }]) {
      const project = oneRally('away', contacts, extra)
      expect(conceded(project)).toEqual([])
      expect(matchStats(project).teams[0]!.concededAces).toBe(1)
    }
  })
})
