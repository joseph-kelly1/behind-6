import { describe, expect, it } from 'vitest'
import { cloneSample } from '../sample.ts'
import { matchingRallies, saveFilter, uniqueRallyIntervals } from './filters.ts'
import { restoreProjectJson, exportProjectJson } from '../persist.ts'
import { blankProject } from './project.ts'

describe('filters and backup', () => {
  it('puts two matching attacks from one rally into a single reel interval', () => {
    const project = cloneSample()
    const set = project.sets[0]
    const rally = set?.rallies.find((item) => item.id === 'r6')
    if (!rally) {
      throw new Error('missing long rally')
    }
    rally.contacts.push({
      id: 'c6-extra',
      time: 36.9,
      team: 'home',
      playerId: 'h4',
      skill: 'attack',
      outcome: 'play',
      grade: '',
      phase: 'transition',
      origin: { x: 2, y: 6 },
      end: { x: 3, y: 14 },
      nextId: null,
    })
    const matches = matchingRallies(project, { team: 'home', skill: 'attack', confirmedOnly: true, setId: 'set-1' })
    const intervals = uniqueRallyIntervals(matches.filter((match) => match.rally.id === 'r6'))
    expect(matches.find((match) => match.rally.id === 'r6')?.contacts.length).toBeGreaterThanOrEqual(2)
    expect(intervals).toHaveLength(1)
    expect(intervals[0]?.id).toBe('r6')
  })

  it('filters scored and conceded rallies and opponent attacks by our rotation', () => {
    const project = cloneSample()
    const conceded = matchingRallies(project, {
      setId: 'set-1',
      team: 'away',
      skill: 'attack',
      result: 'conceded',
      side: 'home',
      rotation: 1,
      rotationSide: 'home',
      confirmedOnly: true,
    })
    expect(conceded.length).toBeGreaterThan(0)
    expect(conceded.every((match) => match.rally.winner === 'away')).toBe(true)
    expect(conceded.every((match) => match.contacts.every((contact) => contact.team === 'away' && contact.skill === 'attack'))).toBe(true)

    const scored = matchingRallies(project, { setId: 'set-1', result: 'scored', side: 'home', confirmedOnly: true })
    expect(scored.every((match) => match.rally.winner === 'home')).toBe(true)
  })

  it('saves a named filter on the project', () => {
    const project = saveFilter(cloneSample(), 'Ridge digs', { team: 'away', skill: 'dig' })
    expect(project.filters.some((item) => item.name === 'Ridge digs')).toBe(true)
  })

  it('restores scores, timestamps, grades and locations into a blank project', () => {
    const original = cloneSample()
    const restored = restoreProjectJson(exportProjectJson(original))
    const blank = blankProject()
    expect(blank.sets[0]?.rallies).toHaveLength(0)
    expect(restored.sets[0]?.rallies[4]?.contacts.find((contact) => contact.id === 'c5b')?.grade).toBe('3')
    expect(restored.sets[0]?.rallies[4]?.start).toBe(24)
    expect(restored.sets[0]?.rallies[4]?.contacts.find((contact) => contact.id === 'c5d')?.origin).toEqual({ x: 1.8, y: 6.2 })
    expect(restored.sets[0]?.rallies.map((rally) => rally.winner)).toEqual(original.sets[0]?.rallies.map((rally) => rally.winner))
  })
})
