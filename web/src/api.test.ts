import { describe, expect, it, vi } from 'vitest'
import { cloneSample } from './sample.ts'
import {
  exportCsvUrl,
  getHistory,
  getHistoryRevision,
  getMatchReport,
  getProject,
  getSession,
  getTiming,
  loginClub,
  putProject,
} from './api.ts'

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

  it('asks for a rotation filtered match report and reads history snapshots', async () => {
    const sample = cloneSample()
    const fetchMock = vi.fn(async (path: string) => {
      if (path === '/api/match-report?setId=set-1&rotationTeam=away&rotation=4') {
        return new Response(
          JSON.stringify({
            sets: [{ id: 'set-1', homeScore: 6, awayScore: 4, rows: [], conflicts: [], complete: false }],
            stats: { players: [], teams: [], partial: true, rubricVersion: 'club-1', rotationRows: [] },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }
      if (path === '/api/history') {
        return new Response(JSON.stringify({ revisions: [{ revision: 2, createdAt: '2026-12-27T00:00:00Z', summary: 'Saved review' }] }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      if (path === '/api/history/2') {
        return new Response(JSON.stringify(sample), { status: 200, headers: { 'Content-Type': 'application/json' } })
      }
      return new Response('missing', { status: 404 })
    })
    vi.stubGlobal('fetch', fetchMock)
    await expect(getMatchReport({ setId: 'set-1', rotationTeam: 'away', rotation: 4 })).resolves.toMatchObject({
      sets: [{ id: 'set-1', homeScore: 6 }],
    })
    await expect(getHistory()).resolves.toMatchObject({ revisions: [{ revision: 2 }] })
    await expect(getHistoryRevision(2)).resolves.toMatchObject({ name: 'Harbor vs Ridge' })
    vi.unstubAllGlobals()
  })

  it('reads remapped history snapshots at revision 0 and negative revisions', async () => {
    const sample = cloneSample()
    const fetchMock = vi.fn(async (path: string) => {
      if (path === '/api/history') {
        return new Response(
          JSON.stringify({
            revisions: [
              { revision: 0, createdAt: '2026-12-27T02:00:00Z', summary: 'Imported zero' },
              { revision: -1, createdAt: '2026-12-27T01:00:00Z', summary: 'Imported negative' },
            ],
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }
      if (path === '/api/history/0') {
        return new Response(JSON.stringify({ ...sample, name: 'Imported revision zero', revision: 0 }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      if (path === '/api/history/-1') {
        return new Response(JSON.stringify({ ...sample, name: 'Imported revision minus one', revision: -1 }), {
          status: 200,
          headers: { 'Content-Type': 'application/json' },
        })
      }
      return new Response('missing', { status: 404 })
    })
    vi.stubGlobal('fetch', fetchMock)
    await expect(getHistory()).resolves.toMatchObject({
      revisions: [{ revision: 0 }, { revision: -1 }],
    })
    await expect(getHistoryRevision(0)).resolves.toMatchObject({ name: 'Imported revision zero', revision: 0 })
    await expect(getHistoryRevision(-1)).resolves.toMatchObject({ name: 'Imported revision minus one', revision: -1 })
    vi.unstubAllGlobals()
  })

  it('reads the club session and builds a rotation filtered CSV URL', async () => {
    const fetchMock = vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/session') {
        return new Response(
          JSON.stringify({
            mode: 'club',
            user: { id: 'm1', name: 'Alex', role: 'coach' },
            club: { id: 'c1', name: 'Harbor' },
            owner: false,
            policy: { ballDetection: true, rallySuggestions: false, playerUpload: false, playerExport: false },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }
      if (path === '/api/login' && init?.method === 'POST') {
        expect(JSON.parse(String(init.body))).toEqual({ clubId: 'c1', name: 'Alex', password: 'password1' })
        return new Response(
          JSON.stringify({
            mode: 'club',
            user: { id: 'm1', name: 'Alex', role: 'coach' },
            club: { id: 'c1', name: 'Harbor' },
            owner: false,
            policy: { ballDetection: true, rallySuggestions: true, playerUpload: false, playerExport: false },
          }),
          { status: 200, headers: { 'Content-Type': 'application/json' } },
        )
      }
      return new Response('missing', { status: 404 })
    })
    vi.stubGlobal('fetch', fetchMock)
    await expect(getSession()).resolves.toMatchObject({ mode: 'club', user: { role: 'coach' } })
    await expect(loginClub({ clubId: 'c1', name: 'Alex', password: 'password1' })).resolves.toMatchObject({
      club: { name: 'Harbor' },
    })
    expect(exportCsvUrl({ setId: 'set-1', rotationTeam: 'away', rotation: 4 })).toBe(
      '/api/export.csv?setId=set-1&rotationTeam=away&rotation=4',
    )
    vi.unstubAllGlobals()
  })
})
