import { describe, expect, it } from 'vitest'
import { cloneSample } from './sample.ts'
import { exportProjectJson, restoreProjectJson } from './persist.ts'
import { parseProject } from './schema.ts'

describe('project schema', () => {
  it('still reads an old v1 sample with no Stage 2 fields', () => {
    const parsed = parseProject(cloneSample())
    expect(parsed.version).toBe(1)
    expect(parsed.sets[0]?.rallies[0]?.contacts[0]?.skill).toBe('serve')
    expect(parsed.rules).toBeUndefined()
    expect(parsed.sets[0]?.changes).toBeUndefined()
  })

  it('keeps Stage 2 fields and unknown keys through parse and JSON restore', () => {
    const sample = cloneSample()
    const set = sample.sets[0]
    const rally = set?.rallies[0]
    const contact = rally?.contacts[0]
    if (!set || !rally || !contact) {
      throw new Error('missing sample play')
    }
    const incoming = {
      ...sample,
      rubricVersion: 'club-2026',
      rules: { maxSubstitutions: 12, allowLibero: true },
      extraNote: 'keep-me',
      sets: [
        {
          ...set,
          homeSetters: [4],
          awaySetters: [3],
          changes: [
            {
              id: 'chg-1',
              rallyId: rally.id,
              kind: 'substitution',
              team: 'home',
              slot: 2,
              playerId: 'h7',
              reason: 'ankle',
            },
          ],
          rallies: [
            {
              ...rally,
              cause: 'attack-error',
              contacts: [
                {
                  ...contact,
                  type: 'jump',
                  target: '5',
                  tempo: 'high',
                  linkedId: rally.contacts[1]?.id ?? null,
                  assist: false,
                  opportunity: true,
                  controlled: true,
                  disputed: false,
                  participants: ['h4'],
                  blockCredit: 'touch',
                  customTag: 'keep-contact',
                },
                ...rally.contacts.slice(1),
              ],
            },
            ...set.rallies.slice(1),
          ],
        },
        ...sample.sets.slice(1),
      ],
    }

    const parsed = parseProject(incoming)
    expect(parsed.rubricVersion).toBe('club-2026')
    expect(parsed.rules).toMatchObject({ maxSubstitutions: 12, allowLibero: true })
    expect((parsed as { extraNote?: string }).extraNote).toBe('keep-me')
    expect(parsed.sets[0]?.homeSetters).toEqual([4])
    expect(parsed.sets[0]?.changes?.[0]).toMatchObject({ kind: 'substitution', playerId: 'h7', slot: 2 })
    expect(parsed.sets[0]?.rallies[0]?.cause).toBe('attack-error')
    expect(parsed.sets[0]?.rallies[0]?.contacts[0]).toMatchObject({
      type: 'jump',
      target: '5',
      tempo: 'high',
      opportunity: true,
      blockCredit: 'touch',
    })
    expect((parsed.sets[0]?.rallies[0]?.contacts[0] as { customTag?: string }).customTag).toBe('keep-contact')

    const restored = restoreProjectJson(exportProjectJson(parsed))
    expect(restored.sets[0]?.changes?.[0]?.playerId).toBe('h7')
    expect(restored.sets[0]?.rallies[0]?.contacts[0]?.participants).toEqual(['h4'])
    expect((restored as { extraNote?: string }).extraNote).toBe('keep-me')
  })
})
