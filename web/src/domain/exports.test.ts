import { describe, expect, it } from 'vitest'
import { clipSources, paddingProblem } from './exports.ts'
import type { RallyMatch } from './filters.ts'

function match(rallyId: string, contactIds: string[]) {
  return { rally: { id: rallyId }, contacts: contactIds.map((id) => ({ id })) } as unknown as RallyMatch
}

describe('clip sources', () => {
  const matches = [match('r1', ['c1', 'c2']), match('r2', ['c1'])]

  it('uses each matching rally once in full rally mode', () => {
    expect(clipSources(matches, 'rally')).toEqual([{ rallyId: 'r1' }, { rallyId: 'r2' }])
  })

  it('keeps every matching contact with its rally in contact mode', () => {
    expect(clipSources(matches, 'contact')).toEqual([
      { rallyId: 'r1', contactId: 'c1' },
      { rallyId: 'r1', contactId: 'c2' },
      { rallyId: 'r2', contactId: 'c1' },
    ])
  })

  it('rejects empty, negative, long and too short padding', () => {
    expect(paddingProblem('rally', '2', '1')).toBeNull()
    expect(paddingProblem('rally', '0', '0')).toBeNull()
    for (const before of ['', '-1', '11', 'x']) expect(paddingProblem('rally', before, '1')).not.toBeNull()
    expect(paddingProblem('contact', '0', '0.2')).not.toBeNull()
  })
})
