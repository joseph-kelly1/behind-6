import { describe, expect, it } from 'vitest'
import { cloneSample } from '../sample.ts'
import { applySuggestions, insertRally, mergeWithNext, rallyAtTime, splitRally, trimRally } from './timeline.ts'
import { exportProjectJson, restoreProjectJson } from '../persist.ts'
import { frameForTime, stepTime, timeForFrame } from './video.ts'

describe('timeline edits', () => {
  it('splits a merged rally and keeps contacts on the correct side', () => {
    const set = cloneSample().sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    const merged = mergeWithNext(set, 'r1')
    const combined = merged.rallies.find((rally) => rally.id === 'r1')
    expect(combined?.end).toBe(10.1)
    const split = splitRally(merged, 'r1', 7.2)
    const left = split.rallies.find((rally) => rally.id === 'r1')
    const right = split.rallies.find((rally) => rally.start === 7.2)
    expect(left?.contacts.every((contact) => contact.time < 7.2)).toBe(true)
    expect(right?.contacts.some((contact) => contact.id === 'c2a')).toBe(true)
  })

  it('restores a missing rally in a gap', () => {
    const set = cloneSample().sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    const without = { ...set, rallies: set.rallies.filter((rally) => rally.id !== 'r2') }
    const restored = insertRally(without, 8.0, 2.1)
    expect(restored.rallies.some((rally) => rally.start === 8.0)).toBe(true)
  })

  it('keeps edited rallies when suggestions rerun', () => {
    const set = cloneSample().sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    const next = applySuggestions(set, [
      { start: 2.0, end: 6.4 },
      { start: 10.4, end: 11.6 },
    ])
    expect(next.rallies.some((rally) => rally.id === 'r1' && rally.contacts.length > 0)).toBe(true)
    expect(next.rallies.some((rally) => rally.start === 10.4 && rally.contacts.length === 0)).toBe(true)
  })

  it('keeps manual cuts after a suggestion rerun and a save reload', () => {
    const set = cloneSample().sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    const blankCuts = {
      ...set,
      rallies: [],
    }
    const inserted = insertRally(blankCuts, 10.4, 1.2)
    const split = splitRally(
      {
        ...inserted,
        rallies: inserted.rallies.map((rally) => ({ ...rally, end: 14 })),
      },
      inserted.rallies[0]?.id ?? '',
      12.2,
    )
    const trimmed = trimRally(split, split.rallies[0]?.id ?? '', 10.6, 12.2)
    const rerun = applySuggestions(trimmed, [{ start: 20, end: 22 }])
    expect(rerun.rallies.some((rally) => rally.start === 10.6)).toBe(true)
    expect(rerun.rallies.some((rally) => rally.start === 12.2)).toBe(true)

    const project = cloneSample()
    project.sets[0] = rerun
    const restored = restoreProjectJson(exportProjectJson(project)).sets[0]
    if (!restored) {
      throw new Error('missing restored set')
    }
    const again = applySuggestions(restored, [{ start: 30, end: 32 }])
    expect(again.rallies.some((rally) => rally.start === 10.6)).toBe(true)
    expect(again.rallies.some((rally) => rally.start === 12.2)).toBe(true)
  })

  it('prefers the rally that starts on a shared split boundary', () => {
    const set = cloneSample().sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    const split = splitRally(set, 'r1', 4.2)
    const right = split.rallies.find((rally) => rally.start === 4.2)
    expect(right).toBeTruthy()
    expect(rallyAtTime(split, 4.2)?.id).toBe(right?.id)
  })

  it('refuses to insert a rally that overlaps an existing cut', () => {
    const set = cloneSample().sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    const next = insertRally(set, 3.0, 2)
    expect(next.rallies).toHaveLength(set.rallies.length)
  })

  it('clears a nextId that would point into the other half after a split', () => {
    const set = cloneSample().sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    const split = splitRally(set, 'r5', 26.8)
    const left = split.rallies.find((rally) => rally.id === 'r5')
    const attack = left?.contacts.find((contact) => contact.id === 'c5d')
    expect(attack?.nextId).toBeNull()
  })

  it('clears a dangling nextId after a trim drops the linked contact', () => {
    const set = cloneSample().sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    const trimmed = trimRally(set, 'r5', 24.0, 26.8)
    const attack = trimmed.rallies.find((rally) => rally.id === 'r5')?.contacts.find((contact) => contact.id === 'c5d')
    expect(attack?.nextId).toBeNull()
  })
})

describe('source timestamps', () => {
  it('maps a frame index to the source presentation time', () => {
    const times = [0, 0.041, 0.090, 0.130]
    expect(timeForFrame(times, 30, 2)).toBe(0.09)
    expect(frameForTime(times, 30, 0.09)).toBe(2)
    expect(stepTime(times, 30, 0.041, 1)).toBe(0.09)
  })
})
