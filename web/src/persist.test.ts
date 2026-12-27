import { afterEach, describe, expect, it, vi } from 'vitest'
import { cloneSample } from './sample.ts'
import { saveLocalProject, saveLocalTimes, stampRevision } from './persist.ts'

describe('local persistence', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
    localStorage.clear()
  })

  it('still saves the project when timing storage hits a quota error', () => {
    const project = cloneSample()
    const setItem = vi.spyOn(Storage.prototype, 'setItem').mockImplementation((key: string) => {
      if (key === 'behind6.times') {
        throw new DOMException('quota', 'QuotaExceededError')
      }
    })
    expect(saveLocalTimes({ clip: [0, 0.04] })).toBe(false)
    expect(saveLocalProject(project)).toBe(true)
    setItem.mockRestore()
  })

  it('stamps undo and restore payloads with the latest server revision', () => {
    const older = { ...cloneSample(), revision: 1 }
    expect(stampRevision(older, 4).revision).toBe(4)
    expect(stampRevision(older, 4).name).toBe(older.name)
  })
})
