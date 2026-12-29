import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import App from './App.tsx'
import { cloneSample } from './sample.ts'
import { exportProjectJson } from './persist.ts'
import type { Project } from './schema.ts'

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
}

function sampleWithVideo(revision = 1): Project {
  const project = cloneSample()
  project.revision = revision
  const first = project.sets[0]
  const second = project.sets[1]
  if (first) first.videoId = 'sample-set-1'
  if (second) second.videoId = 'sample-set-2'
  return project
}

afterEach(() => {
  vi.unstubAllGlobals()
  vi.useRealTimers()
  localStorage.clear()
})

describe('Behind 6 app', () => {
  it('opens the local sample without a server', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new Error('offline'))))
    render(<App />)
    await waitFor(() => {
      expect(screen.getByRole('heading', { name: 'Behind 6' })).toBeInTheDocument()
    })
    expect(screen.getByText(/Harbor vs Ridge/)).toBeInTheDocument()
    expect(within(screen.getByRole('navigation', { name: 'Main views' })).getByRole('button', { name: 'Review' })).toBeInTheDocument()
  })

  it('applies a dated substitution, return, and libero replacement to the active six', async () => {
    localStorage.clear()
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new Error('offline'))))
    const user = userEvent.setup()
    render(<App />)
    await screen.findByRole('heading', { name: 'Behind 6' })
    await user.click(screen.getByRole('button', { name: /Rally 1 ·/ }))
    const sample = cloneSample()
    const homeSixth = sample.home.players[6]!
    const first = sample.home.players.find((player) => player.id === sample.sets[0]!.homeLineup[0])!
    await user.selectOptions(screen.getByLabelText('Lineup team'), 'home')
    await user.selectOptions(screen.getByLabelText('Lineup change type'), 'substitution')
    await user.selectOptions(screen.getByLabelText('Lineup slot'), '1')
    await user.selectOptions(screen.getByLabelText('Lineup player'), homeSixth.id)
    await user.click(screen.getByRole('button', { name: 'Add lineup change' }))
    expect(screen.getByText(`1. #${homeSixth.number} ${homeSixth.name}`)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /Rally 2 ·/ }))
    await user.selectOptions(screen.getByLabelText('Lineup change type'), 'return')
    await user.selectOptions(screen.getByLabelText('Lineup player'), homeSixth.id)
    await user.click(screen.getByRole('button', { name: 'Add lineup change' }))
    expect(screen.getByText(`1. #${first.number} ${first.name}`)).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Lineup change type'), 'libero')
    await user.selectOptions(screen.getByLabelText('Lineup slot'), '5')
    await user.selectOptions(screen.getByLabelText('Lineup player'), homeSixth.id)
    await user.click(screen.getByRole('button', { name: 'Add lineup change' }))
    expect(screen.getByText(`5. #${homeSixth.number} ${homeSixth.name}`)).toBeInTheDocument()
  })

  it('opens the chosen rally after leaving the court view and remounting video', async () => {
    const project = sampleWithVideo()
    vi.stubGlobal(
      'fetch',
      vi.fn(async (path: string) => {
        if (path === '/api/project') return json(project)
        if (path.endsWith('/timing')) return json({ times: [0, 0.04, 24], duration: 60, fps: 25 })
        if (path.startsWith('/api/report')) {
          return json({ rows: [], homeScore: 0, awayScore: 0, stats: [] })
        }
        return json({}, 404)
      }),
    )
    const user = userEvent.setup()
    render(<App />)
    await screen.findByText(/server project/)
    await user.click(within(screen.getByRole('navigation', { name: 'Main views' })).getByRole('button', { name: 'Court' }))
    await user.click(screen.getByRole('button', { name: /Open rally at 26.4s/ }))
    const video = await waitFor(() => {
      const node = document.querySelector('video')
      if (!node) throw new Error('video missing')
      return node
    })
    Object.defineProperty(video, 'readyState', { configurable: true, value: 1 })
    video.dispatchEvent(new Event('loadedmetadata'))
    expect(screen.getByText(/24.00s to 29.60s/)).toBeInTheDocument()
    expect(video.currentTime).toBe(24)
  })

  it('sends the latest server revision after undo, restore and keep my edits', async () => {
    let revision = 1
    const puts: number[] = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (path: string, init?: RequestInit) => {
        if (path === '/api/project' && (!init || init.method === 'GET' || !init.method)) {
          return json(sampleWithVideo(revision))
        }
        if (path === '/api/project' && init?.method === 'PUT') {
          const body = JSON.parse(String(init.body)) as Project
          puts.push(body.revision)
          if (body.revision !== revision) {
            return json({ detail: 'stale revision', revision }, 409)
          }
          revision += 1
          return json({ ...body, revision })
        }
        if (path.endsWith('/timing')) return json({ times: [0], duration: 60, fps: 30 })
        if (path.startsWith('/api/report')) return json({ rows: [], homeScore: 0, awayScore: 0, stats: [] })
        return json({}, 404)
      }),
    )
    const user = userEvent.setup()
    render(<App />)
    await screen.findByText(/server project/)
    await user.click(within(screen.getByRole('navigation', { name: 'Main views' })).getByRole('button', { name: 'Team' }))
    const matchName = screen.getByDisplayValue('Harbor vs Ridge')
    await user.clear(matchName)
    await user.type(matchName, 'Harbor edited')
    await waitFor(() => expect(puts.length).toBeGreaterThan(0), { timeout: 2000 })
    await user.click(within(screen.getByRole('navigation', { name: 'Main views' })).getByRole('button', { name: 'Review' }))
    await user.keyboard('z')
    await waitFor(() => expect(puts.length).toBeGreaterThan(1), { timeout: 2000 })
    expect(puts.at(-1)).toBeGreaterThan(1)

    const restore = new File([exportProjectJson(cloneSample())], 'project.json', { type: 'application/json' })
    await user.click(within(screen.getByRole('navigation', { name: 'Main views' })).getByRole('button', { name: 'Backup' }))
    const input = screen.getByLabelText('Restore project JSON')
    await user.upload(input, restore)
    await waitFor(() => expect(puts.at(-1)).toBe(revision - 1), { timeout: 2000 })
  })

  it('waits for a slow save before it sends the next edit', async () => {
    let revision = 1
    let stored = ''
    const statuses: number[] = []
    let release = () => {}
    vi.stubGlobal(
      'fetch',
      vi.fn(async (path: string, init?: RequestInit) => {
        if (path === '/api/project' && init?.method === 'PUT') {
          const body = JSON.parse(String(init.body)) as Project
          const stale = body.revision !== revision
          if (!stale) {
            revision += 1
            stored = body.name
          }
          statuses.push(stale ? 409 : 200)
          const reply = stale ? json({ detail: 'stale revision', revision }, 409) : json({ ...body, revision })
          if (statuses.length === 1) await new Promise<void>((resolve) => { release = resolve })
          return reply
        }
        if (path === '/api/project') return json(sampleWithVideo(revision))
        if (path.endsWith('/timing')) return json({ times: [0], duration: 60, fps: 30 })
        if (path.startsWith('/api/report')) return json({ rows: [], homeScore: 0, awayScore: 0, stats: [] })
        return json({}, 404)
      }),
    )
    const user = userEvent.setup()
    render(<App />)
    await screen.findByText(/server project/)
    await user.click(within(screen.getByRole('navigation', { name: 'Main views' })).getByRole('button', { name: 'Team' }))
    const matchName = screen.getByDisplayValue('Harbor vs Ridge')
    await user.type(matchName, ' one')
    await waitFor(() => expect(statuses).toHaveLength(1), { timeout: 2000 })
    await user.type(matchName, ' two')
    await new Promise((resolve) => setTimeout(resolve, 500))
    release()
    await waitFor(() => expect(stored).toBe('Harbor vs Ridge one two'), { timeout: 2000 })
    expect(statuses).toEqual([200, 200])
    expect(screen.queryByText(/Another save reached the server first/)).not.toBeInTheDocument()
    await screen.findByText(/Saved revision 3/)
  })

  it('filters rotation stats for both teams and keeps film links', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new Error('offline'))))
    const user = userEvent.setup()
    render(<App />)
    await screen.findByRole('heading', { name: 'Behind 6' })
    const nav = () => within(screen.getByRole('navigation', { name: 'Main views' }))
    await user.click(nav().getByRole('button', { name: 'Report' }))
    expect(screen.getByRole('heading', { name: 'Rotation stats' })).toBeInTheDocument()
    expect(screen.getByLabelText('Reference team')).toHaveValue('home')
    await user.selectOptions(screen.getByLabelText('Rotation filter'), '1')
    expect(screen.getAllByText(/Watch contributing rally/).length).toBeGreaterThan(0)
    await user.selectOptions(screen.getByLabelText('Reference team'), 'away')
    expect(screen.getByLabelText('Reference team')).toHaveValue('away')
    await user.click(screen.getByRole('button', { name: 'Whole match' }))
    expect(screen.getByText(/Totals cover the whole match/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Rotation' }))
    await user.click(nav().getByRole('button', { name: 'Review' }))
    expect(screen.queryByRole('button', { name: /substitut/i })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /libero/i })).not.toBeInTheDocument()
    expect(screen.getAllByText(/on court/).length).toBeGreaterThan(0)
  })

  it('batch reviews selected rallies, skips invalid confirms and undoes the change', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new Error('offline'))))
    const user = userEvent.setup()
    render(<App />)
    await screen.findByRole('heading', { name: 'Behind 6' })
    expect(screen.getByLabelText('Review filter')).toHaveValue('all')
    expect(screen.getAllByRole('button', { name: /Rally \d+ ·/ })).toHaveLength(10)

    await user.click(screen.getByLabelText('Select rally 1'))
    await user.click(screen.getByRole('button', { name: 'Unconfirm selected' }))
    expect(screen.getByRole('button', { name: /Rally 1 · 2.0s · home$/ })).toBeInTheDocument()
    expect(screen.getByText(/Harbor rotation/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Confirm selected' }))
    expect(screen.getByRole('button', { name: /Rally 1 · 2.0s · home · confirmed/ })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Insert rally' }))
    const openRally = await screen.findByRole('button', { name: /open/ })
    const openIndex = openRally.textContent?.match(/Rally (\d+)/)?.[1]
    expect(openIndex).toBeTruthy()
    await user.click(screen.getByLabelText(`Select rally ${openIndex}`))
    await user.click(screen.getByRole('button', { name: 'Confirm selected' }))
    expect(screen.getByText('Skipped records')).toBeInTheDocument()
    expect(screen.getByText(/Confirm needs an explicit winner/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Correct to Ridge' }))
    expect(screen.getByRole('button', { name: new RegExp(`Rally ${openIndex} · .* · away`) })).toBeInTheDocument()

    await user.keyboard('z')
    expect(screen.getByRole('button', { name: new RegExp(`Rally ${openIndex} · .* · open`) })).toBeInTheDocument()

    await user.selectOptions(screen.getByLabelText('Review filter'), 'needs-review')
    expect(screen.getByRole('button', { name: new RegExp(`Rally ${openIndex} ·`) })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Rally 2 ·/ })).not.toBeInTheDocument()
  })

  it('shows a player with a blank number as the name alone', async () => {
    localStorage.clear()
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new Error('offline'))))
    const user = userEvent.setup()
    render(<App />)
    await screen.findByRole('heading', { name: 'Behind 6' })
    const sample = cloneSample()
    const first = sample.home.players.find((player) => player.id === sample.sets[0]!.homeLineup[0])!
    await user.click(screen.getByRole('button', { name: 'Team' }))
    const slot = sample.home.players.findIndex((player) => player.id === first.id) + 1
    const number = screen.getByLabelText(`${sample.home.name} player ${slot} number`)
    expect(number).toHaveAttribute('placeholder', 'No number')
    expect(screen.getByText('Leave the number blank for a player in a plain shirt.')).toBeInTheDocument()
    await user.clear(number)
    await user.click(screen.getByRole('button', { name: 'Review' }))
    await user.click(screen.getByRole('button', { name: /Rally 1 ·/ }))
    expect(screen.getByText(`1. ${first.name}`)).toBeInTheDocument()
    expect(screen.queryByText(`1. #${first.number} ${first.name}`)).not.toBeInTheDocument()
  })

  it('keeps the local sample free of a login form', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new Error('offline'))))
    render(<App />)
    await screen.findByRole('heading', { name: 'Behind 6' })
    expect(screen.queryByLabelText('Password')).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Sign in' })).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Detection on' })).toBeInTheDocument()
  })

  it('asks a logged out club visitor to sign in and hides private film', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (path: string) => {
        if (path === '/api/session') {
          return json({
            mode: 'club',
            user: null,
            club: null,
            owner: false,
            policy: { ballDetection: false, rallySuggestions: false, playerUpload: false, playerExport: false },
          })
        }
        if (path === '/api/clubs') {
          return json({ clubs: [{ id: 'c1', name: 'Harbor Club' }] })
        }
        if (path === '/api/project') {
          throw new Error('project should stay hidden')
        }
        return json({}, 404)
      }),
    )
    render(<App />)
    expect(await screen.findByRole('button', { name: 'Sign in' })).toBeInTheDocument()
    expect(screen.getByLabelText('Club')).toHaveValue('c1')
    expect(screen.queryByText(/Harbor vs Ridge/)).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /Rally 1/ })).not.toBeInTheDocument()
  })

  it('lets a player watch film and blocks keyboard winner edits', async () => {
    const project = sampleWithVideo()
    vi.stubGlobal(
      'fetch',
      vi.fn(async (path: string, init?: RequestInit) => {
        if (path === '/api/session') {
          return json({
            mode: 'club',
            user: { id: 'p1', name: 'Riley', role: 'player' },
            club: { id: 'c1', name: 'Harbor Club' },
            owner: false,
            policy: { ballDetection: true, rallySuggestions: true, playerUpload: false, playerExport: false },
          })
        }
        if (path === '/api/project' && init?.method === 'PUT') {
          throw new Error('player must not save the project')
        }
        if (path === '/api/project') return json(project)
        if (path.endsWith('/timing')) return json({ times: [0], duration: 60, fps: 30 })
        if (path.startsWith('/api/match-report')) {
          return json({ sets: [], stats: null })
        }
        if (path.startsWith('/api/report')) {
          return json({ rows: [], homeScore: 0, awayScore: 0, stats: [] })
        }
        if (path === '/api/playlists') return json({ playlists: [] })
        if (path === '/api/corrections') return json({ corrections: [] })
        if (path === '/api/members') return json({ members: [] })
        return json({}, 404)
      }),
    )
    const user = userEvent.setup()
    render(<App />)
    expect(await screen.findByText(/Loaded Harbor Club film/)).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: /Rally 1 ·/ }))
    expect(screen.getByRole('button', { name: 'Harbor won' })).toBeDisabled()
    expect(screen.getByRole('button', { name: /^Confirm point$/ })).toBeDisabled()
    await user.keyboard('2')
    expect(screen.getByRole('button', { name: /Rally 1 · 2.0s · home · confirmed/ })).toBeInTheDocument()
    await user.click(within(screen.getByRole('navigation', { name: 'Main views' })).getByRole('button', { name: 'Report' }))
    expect(screen.getByRole('button', { name: 'Download CSV report' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Download player reel' })).toBeDisabled()
  })

  it('leaves Enter and Space to a focused button and keeps the other shortcuts', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new Error('offline'))))
    const user = userEvent.setup()
    render(<App />)
    await screen.findByRole('heading', { name: 'Behind 6' })
    await user.click(screen.getByRole('button', { name: /Rally 1 ·/ }))
    await user.keyboard('1')
    expect(screen.getByRole('button', { name: /^Rally 1 · [\d.]+s · home$/ })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Next frame' }))
    await user.keyboard('{Enter}')
    expect(screen.getByRole('button', { name: /^Rally 1 · [\d.]+s · home$/ })).toBeInTheDocument()
    await user.keyboard(' ')
    expect(screen.getByRole('button', { name: 'Play' })).toBeInTheDocument()

    await user.keyboard('2')
    expect(screen.getByRole('button', { name: /^Rally 1 · [\d.]+s · away$/ })).toBeInTheDocument()
  })

  it('names the serving team and the rally winners by team name, not home or away', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new Error('offline'))))
    const user = userEvent.setup()
    render(<App />)
    await screen.findByRole('heading', { name: 'Behind 6' })
    await user.click(screen.getByRole('button', { name: /Rally 1 ·/ }))
    await user.keyboard('2')
    expect(screen.getByText(/^Serving Harbor/)).toBeInTheDocument()
    expect(screen.queryByText(/^Serving home/)).not.toBeInTheDocument()

    await user.click(within(screen.getByRole('navigation', { name: 'Main views' })).getByRole('button', { name: 'Report' }))
    const row = screen.getAllByRole('row').find((item) => item.querySelector('td')?.textContent === '1' && item.textContent?.includes('Ridge'))!
    const cells = within(row).getAllByRole('cell')
    expect(cells[2]).toHaveTextContent('Harbor')
    expect(cells[5]).toHaveTextContent('Ridge')
    expect(row.textContent).not.toMatch(/\b(home|away)\b/)
  })

  it('shows the inspecting hint for remapped revision 0 and keeps negative revisions', async () => {
    const project = sampleWithVideo(4)
    const zero = { ...cloneSample(), name: 'Imported revision zero', revision: 0 }
    const negative = { ...cloneSample(), name: 'Imported revision minus one', revision: -1 }
    const puts: Array<{ revision: number; name: string }> = []
    vi.stubGlobal(
      'fetch',
      vi.fn(async (path: string, init?: RequestInit) => {
        if (path === '/api/session') {
          return json({
            mode: 'local',
            user: null,
            club: null,
            owner: true,
            policy: { ballDetection: true, rallySuggestions: true, playerUpload: true, playerExport: true },
          })
        }
        if (path === '/api/project' && (!init || init.method === 'GET' || !init.method)) {
          return json(project)
        }
        if (path === '/api/project' && init?.method === 'PUT') {
          const body = JSON.parse(String(init.body)) as Project
          puts.push({ revision: body.revision, name: body.name })
          project.revision = body.revision + 1
          project.name = body.name
          return json({ ...body, revision: project.revision })
        }
        if (path === '/api/history') {
          return json({
            revisions: [
              { revision: 4, createdAt: '2026-12-27T03:00:00Z', summary: 'Current save' },
              { revision: 0, createdAt: '2026-12-27T02:00:00Z', summary: 'Imported zero' },
              { revision: -1, createdAt: '2026-12-27T01:00:00Z', summary: 'Imported negative' },
            ],
          })
        }
        if (path === '/api/history/0') return json(zero)
        if (path === '/api/history/-1') return json(negative)
        if (path.endsWith('/timing')) return json({ times: [0], duration: 60, fps: 30 })
        if (path.startsWith('/api/match-report')) return json({ sets: [], stats: null })
        if (path.startsWith('/api/report')) return json({ rows: [], homeScore: 0, awayScore: 0, stats: [] })
        return json({}, 404)
      }),
    )
    const user = userEvent.setup()
    render(<App />)
    await screen.findByText(/server project/)
    await user.click(within(screen.getByRole('navigation', { name: 'Main views' })).getByRole('button', { name: 'Backup' }))
    await user.click(screen.getByRole('button', { name: 'Load edit history' }))
    expect(await screen.findByRole('heading', { name: 'Edit history' })).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /Revision 0 · Imported zero/ }))
    expect(await screen.findByText('Inspecting revision 0. Restore writes a new revision and keeps the old ones.')).toBeInTheDocument()
    expect(screen.getByText(/Inspecting revision 0: Imported revision zero/)).toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: /Revision -1 · Imported negative/ }))
    expect(await screen.findByText('Inspecting revision -1. Restore writes a new revision and keeps the old ones.')).toBeInTheDocument()

    const restoreButtons = screen.getAllByRole('button', { name: 'Restore' })
    await user.click(restoreButtons[1]!)
    await waitFor(() => expect(puts.at(-1)?.name).toBe('Imported revision zero'))
    expect(puts.at(-1)?.revision).toBe(4)
  })

  it('scopes report matches to the current set', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => Promise.reject(new Error('offline'))))
    const user = userEvent.setup()
    render(<App />)
    await screen.findByRole('heading', { name: 'Behind 6' })
    const nav = () => within(screen.getByRole('navigation', { name: 'Main views' }))
    await user.click(nav().getByRole('button', { name: 'Report' }))
    expect(screen.getByText(/confirmed rallies match/)).toBeInTheDocument()
    const firstCount = screen.getByText(/confirmed rallies match/).textContent
    await user.click(nav().getByRole('button', { name: 'Review' }))
    await user.click(screen.getByRole('button', { name: /Set 2/ }))
    await user.click(nav().getByRole('button', { name: 'Report' }))
    expect(screen.getByText(/confirmed rallies match/).textContent).not.toBe(firstCount)
    expect(screen.queryByText(/Watch rally 2.0s/)).not.toBeInTheDocument()
  })
})
