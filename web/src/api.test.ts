import { describe, expect, it, vi } from 'vitest'
import { cloneSample } from './sample.ts'
import { getProject, getTiming, putProject } from './api.ts'

describe('project API', () => {
  it('reads the project object from GET /api/project', async () => {
    const sample = cloneSample()
    vi.stubGlobal(
      'fetch',
      vi.fn(async () => new Response(JSON.stringify(sample), { status: 200, headers: { 'Content-Type': 'application/json' } })),
    )
    await expect(getProject()).resolves.toMatchObject({ name: 'Harbor vs Ridge', version: 1 })
    vi.unstubAllGlobals()
  })

  it('sends the full project and reads the incremented revision', async () => {
    const sample = cloneSample()
    const saved = { ...sample, revision: sample.revision + 1 }
    const fetchMock = vi.fn(async (_path: string, init?: RequestInit) => {
      expect(init?.method).toBe('PUT')
      expect(JSON.parse(String(init?.body))).toMatchObject({ revision: 1, name: 'Harbor vs Ridge' })
      return new Response(JSON.stringify(saved), { status: 200, headers: { 'Content-Type': 'application/json' } })
    })
    vi.stubGlobal('fetch', fetchMock)
    await expect(putProject(sample)).resolves.toMatchObject({ revision: 2 })
    vi.unstubAllGlobals()
  })

  it('reads source times from GET /api/video/{id}/timing', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (path: string) => {
        expect(path).toBe('/api/video/clip-1/timing')
        return new Response(JSON.stringify({ times: [0, 0.04, 0.09], duration: 1.2, fps: 25 }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }),
    )
    await expect(getTiming('clip-1')).resolves.toEqual({ times: [0, 0.04, 0.09], duration: 1.2, fps: 25 })
    vi.unstubAllGlobals()
  })
})
