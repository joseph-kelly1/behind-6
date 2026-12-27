import { describe, expect, it } from 'vitest'
import { cloneSample } from './sample.ts'

describe('sample project', () => {
  it('opens two named teams, two rosters and opposite ends', () => {
    const project = cloneSample()
    expect(project.home.players.length).toBeGreaterThanOrEqual(6)
    expect(project.away.players.length).toBeGreaterThanOrEqual(6)
    expect(project.sets).toHaveLength(2)
    expect(project.sets[0]?.near).toBe('home')
    expect(project.sets[1]?.near).toBe('away')
    expect(project.sets[0]?.rallies.length).toBeGreaterThanOrEqual(10)
  })

  it('includes an out ball, a block, a linked dig and an unknown player', () => {
    const rallies = cloneSample().sets[0]?.rallies ?? []
    const contacts = rallies.flatMap((rally) => rally.contacts)
    expect(contacts.some((contact) => contact.skill === 'attack' && contact.outcome === 'error' && contact.end && (contact.end.x < 0 || contact.end.x > 9 || contact.end.y < 0 || contact.end.y > 18))).toBe(true)
    expect(contacts.some((contact) => contact.skill === 'block')).toBe(true)
    expect(contacts.some((contact) => contact.skill === 'attack' && contact.nextId)).toBe(true)
    expect(contacts.some((contact) => contact.playerId === null)).toBe(true)
  })
})
