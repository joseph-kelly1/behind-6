import { describe, expect, it } from 'vitest'
import { cloneSample } from '../sample.ts'
import { matchStats } from './matchStats.ts'
import { scoreSet } from './score.ts'
import type { MatchSet, Project } from '../schema.ts'

function rotationFourProject(): Project {
  const project = cloneSample()
  const set = project.sets[0]
  if (!set) {
    throw new Error('missing set')
  }
  const winners: Array<MatchSet['rallies'][number]['winner']> = []
  for (let i = 0; i < 12; i += 1) {
    winners.push('home', 'away')
  }
  winners.push('home', 'replay', 'away')
  set.firstServer = 'away'
  set.homeRotation = 4
  set.awayRotation = 1
  set.rallies = winners.map((winner, index) => ({
    id: `p${index + 1}`,
    start: index,
    end: index + 0.4,
    winner,
    confirmed: true,
    contacts:
      winner === 'home' && index === 24
        ? [
            {
              id: 'opp-attack',
              time: index + 0.1,
              team: 'away',
              playerId: 'a3',
              skill: 'attack',
              outcome: 'error',
              grade: '',
              phase: 'reception',
              origin: null,
              end: null,
              nextId: null,
            },
          ]
        : winner === 'away' && index === 26
          ? [
              {
                id: 'home-attack',
                time: index + 0.1,
                team: 'home',
                playerId: 'h2',
                skill: 'attack',
                outcome: 'kill',
                grade: '',
                phase: 'reception',
                origin: null,
                end: null,
                nextId: null,
              },
            ]
          : [],
  }))
  project.sets = [set]
  return project
}

describe('match stats by pre-rally rotation', () => {
  it('attributes a 12 to 12 side out to rotation four and leaves a replay there', () => {
    const project = rotationFourProject()
    const set = project.sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    const scored = scoreSet(set)
    expect(scored.rows[24]).toMatchObject({ homeScore: 12, awayScore: 12, server: 'away', homeRotation: 4 })
    expect(scored.rows[25]).toMatchObject({ homeScore: 13, awayScore: 12, homeRotation: 5 })
    expect(scored.rows[26]).toMatchObject({ homeScore: 13, awayScore: 12, homeRotation: 5 })

    const all = matchStats(project, { rotationTeam: 'home' })
    const four = matchStats(project, { rotationTeam: 'home', rotation: 4 })
    expect(four.teams.find((row) => row.team === 'home')?.sideOuts).toBeGreaterThan(0)
    expect(four.rotationRows).toHaveLength(6)
    expect(all.rotationRows.map((row) => row.rotation)).toEqual([1, 2, 3, 4, 5, 6])
    expect(four.rotationRows[3]?.teams.find((row) => row.team === 'away')?.attackErrors).toBe(
      four.teams.find((row) => row.team === 'away')?.attackErrors,
    )
  })

  it('counts opponent attacks while home is in the selected rotation', () => {
    const project = rotationFourProject()
    const four = matchStats(project, { rotationTeam: 'home', rotation: 4 })
    const away = four.teams.find((row) => row.team === 'away')
    expect(away?.attackErrors).toBe(1)
    expect(away?.rallyIds).toContain('p25')
    const five = matchStats(project, { rotationTeam: 'home', rotation: 5 })
    expect(five.teams.find((row) => row.team === 'home')?.attackKills).toBe(1)
    expect(five.players.find((row) => row.playerId === 'h2')?.attackKills).toBe(1)
  })

  it('can use the opponent rotation as the reference team', () => {
    const project = cloneSample()
    const homeRef = matchStats(project, { setId: 'set-1', rotationTeam: 'home', rotation: 1 })
    const awayRef = matchStats(project, { setId: 'set-1', rotationTeam: 'away', rotation: 1 })
    expect(homeRef.rotationTeam).toBe('home')
    expect(awayRef.rotationTeam).toBe('away')
    expect(homeRef.teams[0]?.attackAttempts).not.toBe(awayRef.teams[0]?.attackAttempts)
  })

  it('keeps rotation rows independent of the selected rotation filter', () => {
    const project = cloneSample()
    const filtered = matchStats(project, { setId: 'set-1', rotationTeam: 'home', rotation: 2 })
    const unfiltered = matchStats(project, { setId: 'set-1', rotationTeam: 'home' })
    expect(filtered.rotationRows).toEqual(unfiltered.rotationRows)
    expect(filtered.players.find((row) => row.playerId === 'h2')?.attackAttempts).toBeLessThanOrEqual(
      unfiltered.players.find((row) => row.playerId === 'h2')?.attackAttempts ?? 0,
    )
  })

  it('shows empty rates as unavailable and does not invent an ace or assist', () => {
    const project = cloneSample()
    const stats = matchStats(project, { setId: 'set-2' })
    const setter = stats.players.find((row) => row.playerId === 'h1')
    expect(setter?.attackKillRateDisplay).toBeNull()
    expect(setter?.setAssists).toBe(0)
    const lone = cloneSample()
    const set = lone.sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    set.rallies = [
      {
        id: 'lone',
        start: 1,
        end: 3,
        winner: 'home',
        confirmed: true,
        contacts: [
          {
            id: 'serve-only',
            time: 1.1,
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
    lone.sets = [set]
    expect(matchStats(lone).players.find((row) => row.playerId === 'h4')?.serveAces).toBe(0)
  })
})
