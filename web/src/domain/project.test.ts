import { describe, expect, it } from 'vitest'
import { cloneSample } from '../sample.ts'
import { formatPlayer, playerLabel, relinkVideo, updateContact } from './project.ts'
import { verifiedStats } from './stats.ts'

describe('contact corrections and relink', () => {
  it('keeps a verified team point after a player or location correction', () => {
    const set = cloneSample().sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    const moved = updateContact(set, 'r7', 'c7d', { playerId: 'h2', origin: { x: 2.1, y: 6.6 } })
    const rally = moved.rallies.find((item) => item.id === 'r7')
    expect(rally?.confirmed).toBe(true)
    expect(rally?.winner).toBe('home')
    const project = cloneSample()
    project.sets[0] = moved
    expect(verifiedStats(project, 'set-1').find((row) => row.playerId === 'h2')?.kills).toBeGreaterThanOrEqual(1)
  })

  it('relinks film onto a restored set without dropping cuts', () => {
    const set = cloneSample().sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    const restored = { ...set, videoId: 'missing-old-id' }
    const relinked = relinkVideo(restored, 'new-video', 61, 29.97)
    expect(relinked.videoId).toBe('new-video')
    expect(relinked.rallies.map((rally) => rally.id)).toEqual(set.rallies.map((rally) => rally.id))
    expect(relinked.rallies[4]?.contacts.find((contact) => contact.id === 'c5d')?.origin).toEqual({ x: 1.8, y: 6.2 })
  })
})

describe('player labels', () => {
  it('shows the number before the name', () => {
    expect(formatPlayer({ name: 'Sam', number: '7' })).toBe('#7 Sam')
  })

  it('shows the name alone for a blank number or only spaces', () => {
    expect(formatPlayer({ name: 'Sam', number: '' })).toBe('Sam')
    expect(formatPlayer({ name: 'Sam', number: '   ' })).toBe('Sam')
  })

  it('uses the same text for a blank player in a lineup label', () => {
    const project = cloneSample()
    project.home.players[0] = { ...project.home.players[0]!, name: 'Sam', number: '' }
    expect(playerLabel(project, 'home', project.home.players[0]!.id)).toBe('Sam')
  })
})
