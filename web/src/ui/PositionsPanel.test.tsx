import { render, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, beforeAll, describe, expect, it, vi } from 'vitest'
import { cloneSample } from '../sample.ts'
import { PositionsPanel } from './PositionsPanel.tsx'

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
}

beforeAll(() => {
  vi.spyOn(HTMLMediaElement.prototype, 'pause').mockImplementation(() => {})
})
afterEach(() => vi.unstubAllGlobals())

const seen = (playerId: string, position: number, source: string, clear = true) => ({
  playerId, position, source, clear, at: { x: 1.5, y: 7 }, usual: { x: 1.5, y: 7 }, seenAtServe: true,
  anchor: { time: 2.1, x: 1.5, y: 7 }, entryIds: [] as string[],
})
const unseen = {
  playerId: 'h1', position: 1, source: 'expected', clear: false, at: null, usual: { x: 7.5, y: 2 }, seenAtServe: false,
  anchor: null, entryIds: [],
}
const rally = {
  rallyId: 'r1', number: 1, start: 2, end: 5.4, serve: 2.1, team: 'home', serving: true, status: 'ready', reason: null,
  players: [unseen, seen('h2', 2, 'number'), seen('h3', 3, 'rotation', false), seen('h4', 4, 'number'), seen('h5', 5, 'number'),
    seen('h6', 6, 'entered')],
  others: [{ trackId: 9, anchor: { time: 2.3, x: 9, y: 8 }, notPlayer: false, entryIds: [] }],
}

function server(extra: (path: string, init?: RequestInit) => Response | null = () => null) {
  const sent: Array<{ path: string; method: string; body: unknown }> = []
  vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
    if (init?.method) sent.push({ path, method: init.method, body: init.body ? JSON.parse(init.body as string) : null })
    return extra(path, init)
      ?? (path === '/api/jobs' && !init?.method ? json({ jobs: [] })
        : path.startsWith('/api/positions?') ? json({ rallies: [rally] })
        : path.startsWith('/api/positions/rally') ? json(rally)
        : json({ ok: true }))
  }))
  return sent
}

function show() {
  const project = cloneSample()
  project.home.players.find((item) => item.id === 'h3')!.number = ''
  project.sets[0]!.videoId = 'vid_1'
  render(<PositionsPanel project={project} currentSet={project.sets[0]!} dirty={false} />)
  return project
}

describe('PositionsPanel', () => {
  it('lists the six with how the app knows and marks unseen players in words', async () => {
    server()
    show()
    const list = await screen.findByRole('list', { name: 'The six players' })
    const rows = within(list).getAllByRole('listitem')
    expect(rows).toHaveLength(6)
    expect(rows[0]).toHaveTextContent('Not seen')
    expect(rows[1]).toHaveTextContent('Read the number')
    expect(rows[2]).toHaveTextContent('From the rotation and clothes')
    expect(rows[2]).toHaveTextContent('Check this')
    expect(rows[5]).toHaveTextContent('Entered by you')
    expect(screen.getByRole('img', { name: /Position 1, .*not seen, usual place/ })).toBeInTheDocument()
    expect(screen.getByText('1 ready, 0 out of date, 0 not tracked yet, 0 skipped.')).toBeInTheDocument()
    expect(screen.getByText('A name you enter also helps the app recognize that player in the other rallies.')).toBeInTheDocument()
  })

  it('saves a correction, names an unnamed person and places an unseen player by keyboard', async () => {
    const sent = server()
    show()
    const user = userEvent.setup()
    await user.selectOptions(await screen.findByRole('combobox', { name: /Who is at position 3/ }), 'h2')
    await waitFor(() => expect(sent).toHaveLength(1))
    expect(sent[0]).toEqual({
      path: '/api/positions/entries', method: 'PUT',
      body: { setId: 'set-1', rallyId: 'r1', kind: 'name', time: 2.1, x: 1.5, y: 7, playerId: 'h2' },
    })
    await waitFor(() => expect(screen.getByRole('combobox', { name: 'Who is person 1' })).toBeEnabled())
    await user.selectOptions(screen.getByRole('combobox', { name: 'Who is person 1' }), 'Not a player')
    await waitFor(() => expect(sent).toHaveLength(2))
    expect(sent[1]!.body).toMatchObject({ kind: 'name', playerId: null, time: 2.3 })
    await waitFor(() => expect(screen.getByRole('button', { name: /Place .* on the court/ })).toBeEnabled())
    await user.click(screen.getByRole('button', { name: /Place .* on the court/ }))
    await user.type(screen.getByLabelText('Metres from the left sideline'), '8')
    await user.type(screen.getByLabelText('Metres back from the net'), '10')
    await user.click(screen.getByRole('button', { name: 'Save place' }))
    await waitFor(() => expect(sent).toHaveLength(3))
    expect(sent[2]!.body).toEqual({ setId: 'set-1', rallyId: 'r1', kind: 'spot', playerId: 'h1', x: 8, y: -1 })
  })

  it('shows a plain error from the server and the progress of a running job', async () => {
    let started = false
    server((path, init) => {
      if (path !== '/api/jobs') return null
      if (init?.method) {
        started = true
        return json({ detail: 'Player tracking is off. Turn on Player tracking under Local analysis switches.' }, 409)
      }
      return json({ jobs: started ? [{ id: 'job_1', kind: 'positions', status: 'running', progress: 0.5, error: null, cancelRequested: false, request: { setId: 'set-1' } }] : [] })
    })
    show()
    await userEvent.click(await screen.findByRole('button', { name: 'Track players in this set' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Player tracking is off')
    expect(await screen.findByRole('button', { name: 'Cancel tracking' })).toBeEnabled()
    expect(screen.getByRole('progressbar', { name: 'Player tracking progress' })).toHaveValue(0.5)
  })
})
