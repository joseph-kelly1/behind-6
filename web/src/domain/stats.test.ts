import { describe, expect, it } from 'vitest'
import { cloneSample } from '../sample.ts'
import { teamPointsConceded, verifiedStats } from './stats.ts'
import type { Project } from '../schema.ts'

function loneServeProject(): Project {
  const project = cloneSample()
  const set = project.sets[0]
  if (!set) {
    throw new Error('missing set')
  }
  set.rallies = [
    {
      id: 'lone',
      start: 1,
      end: 4,
      winner: 'home',
      confirmed: true,
      contacts: [
        {
          id: 'serve-only',
          time: 1.2,
          team: 'home',
          playerId: 'h4',
          skill: 'serve',
          outcome: 'play',
          grade: '',
          phase: '',
          origin: null,
          end: null,
          nextId: null,
        },
      ],
    },
  ]
  project.sets = [set]
  return project
}

describe('verified stats', () => {
  it('does not award an ace from a lone serve tag', () => {
    const stats = verifiedStats(loneServeProject())
    const server = stats.find((row) => row.playerId === 'h4')
    expect(server?.aces ?? 0).toBe(0)
  })

  it('counts an explicit ace and ignores unconfirmed rallies', () => {
    const project = cloneSample()
    const stats = verifiedStats(project, 'set-1')
    const jonah = stats.find((row) => row.playerId === 'h4')
    expect(jonah?.aces).toBe(1)

    const set = project.sets[0]
    if (!set?.rallies[1]) {
      throw new Error('missing ace rally')
    }
    set.rallies[1].confirmed = false
    const after = verifiedStats(project, 'set-1')
    expect(after.find((row) => row.playerId === 'h4')?.aces ?? 0).toBe(0)
  })

  it('updates both teams after a corrected kill', () => {
    const project = cloneSample()
    const before = verifiedStats(project, 'set-1')
    const luisBefore = before.find((row) => row.playerId === 'h2')
    const set = project.sets[0]
    const rally = set?.rallies.find((item) => item.id === 'r9')
    const attack = rally?.contacts.find((item) => item.id === 'c9f')
    if (!attack || !luisBefore) {
      throw new Error('missing kill contact')
    }
    expect(luisBefore.kills).toBeGreaterThanOrEqual(1)
    attack.outcome = 'play'
    const after = verifiedStats(project, 'set-1')
    expect(after.find((row) => row.playerId === 'h2')?.kills).toBe(luisBefore.kills - 1)
  })

  it('counts a confirmed team kill with an unknown hitter', () => {
    const stats = verifiedStats(cloneSample(), 'set-1')
    const unknown = stats.find((row) => row.team === 'home' && row.playerId === null)
    expect(unknown?.kills).toBe(1)
    expect(unknown?.attacks).toBe(1)
  })

  it('skips replay contacts and counts only attack errors', () => {
    const project = cloneSample()
    const set = project.sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    set.rallies = [
      {
        id: 'replay',
        start: 1,
        end: 3,
        winner: 'replay',
        confirmed: true,
        contacts: [
          {
            id: 'ace-replay',
            time: 1.2,
            team: 'home',
            playerId: 'h4',
            skill: 'serve',
            outcome: 'ace',
            grade: '',
            phase: '',
            origin: null,
            end: null,
            nextId: null,
          },
        ],
      },
      {
        id: 'serve-error',
        start: 4,
        end: 6,
        winner: 'away',
        confirmed: true,
        contacts: [
          {
            id: 'missed-serve',
            time: 4.1,
            team: 'home',
            playerId: 'h4',
            skill: 'serve',
            outcome: 'error',
            grade: '',
            phase: '',
            origin: null,
            end: null,
            nextId: null,
          },
          {
            id: 'attack-error',
            time: 5.2,
            team: 'home',
            playerId: 'h2',
            skill: 'attack',
            outcome: 'error',
            grade: '',
            phase: '',
            origin: null,
            end: null,
            nextId: null,
          },
        ],
      },
    ]
    const stats = verifiedStats(project, 'set-1')
    expect(stats.find((row) => row.playerId === 'h4')?.aces ?? 0).toBe(0)
    expect(stats.find((row) => row.playerId === 'h4')?.errors ?? 0).toBe(0)
    expect(stats.find((row) => row.playerId === 'h2')?.errors).toBe(1)
    expect(teamPointsConceded(set)).toEqual({ home: 1, away: 0 })
  })
})
