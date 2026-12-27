import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { LOCAL_SESSION } from './domain/access.ts'
import { cloneSample } from './sample.ts'
import { exportSeason, getSeason, importSeason, restoreSeason, type SeasonState } from './season.ts'
import { SeasonPanel } from './ui/SeasonPanel.tsx'
import type { Session } from './schema.ts'

const { requestMock } = vi.hoisted(() => ({ requestMock: vi.fn() }))
vi.mock('./api.ts', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./api.ts')>()
  return { ...actual, request: requestMock }
})

const report = {
  matches: [{ id: 'm1', matchKey: 'game-a', sourceName: 'a.json', name: 'North Shore match', playedAt: null, complete: true,
    sets: [{ setId: 's1', name: 'Set 1', homeScore: 25, awayScore: 20, complete: true, conflicts: [] }] }],
  players: [{ playerKey: 'match:m1:home:h1', name: 'Maya Chen', team: 'North Shore', matches: 1,
    stats: { attackAttempts: 2, attackKills: 1, attackErrors: 0, hittingPct: 0.5, serveAces: 1, digs: 0, setAssists: 0, blockShares: 0 },
    identitySources: [{ matchId: 'm1', side: 'home' as const, playerId: 'h1' }] }],
  totals: { homeWins: 1, awayWins: 0, sets: 1, homePoints: 25, awayPoints: 20 },
  matchCount: 1,
}
const state: SeasonState = {
  tournaments: [{ name: 'North Shore Invitational', report }],
  report,
  matchCount: 1,
}
const session = LOCAL_SESSION

beforeEach(() => {
  requestMock.mockReset()
  requestMock.mockResolvedValue(state)
})

describe('season API', () => {
  it('imports a batch and round trips a season bundle', async () => {
    const batch = [
      { sourceName: 'a.json', project: { name: 'match A' } },
      { sourceName: 'b.json', project: { name: 'match B' } },
    ]
    requestMock.mockResolvedValueOnce({ ...state, imported: ['a', 'b'], updated: [], skipped: [] })
    await importSeason({ tournament: 'North Shore Invitational', imports: batch })
    expect(requestMock).toHaveBeenCalledWith('/api/season/import', expect.objectContaining({
      method: 'POST',
      body: JSON.stringify({ tournament: 'North Shore Invitational', imports: batch }),
    }))

    const bundle = { format: 'behind6-season' as const, version: 1 as const, entries: [{ matchKey: 'a' }], aliases: {} }
    requestMock.mockResolvedValueOnce(bundle)
    expect(await exportSeason()).toEqual(bundle)
    requestMock.mockResolvedValueOnce(state)
    expect(await restoreSeason(bundle)).toEqual(state)
    expect(requestMock).toHaveBeenLastCalledWith('/api/season/restore', expect.objectContaining({ body: JSON.stringify(bundle) }))
  })

  it('loads the full season report', async () => {
    expect(await getSeason()).toEqual(state)
    expect(requestMock).toHaveBeenCalledWith('/api/season')
  })
})

describe('SeasonPanel', () => {
  it('shows all tournaments and match score rows', async () => {
    render(<SeasonPanel session={session} project={cloneSample()} dirty={false} />)
    expect(await screen.findByRole('option', { name: 'All tournaments' })).toBeInTheDocument()
    expect(screen.getByText('North Shore match')).toBeInTheDocument()
    expect(screen.getByText('25 to 20')).toBeInTheDocument()
  })

  it('hides imports and player links for a read only player', async () => {
    const playerSession: Session = { ...session, mode: 'club', user: { id: 'p1', name: 'Player', role: 'player' }, owner: false }
    render(<SeasonPanel session={playerSession} project={cloneSample()} dirty={false} />)
    await screen.findByText('North Shore match')
    expect(screen.queryByRole('heading', { name: 'Import reviewed matches' })).not.toBeInTheDocument()
    expect(screen.queryByText('Link player records')).not.toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Export season bundle' })).toBeInTheDocument()
  })

  it('blocks the current project checkbox while edits are unsaved', async () => {
    render(<SeasonPanel session={session} project={cloneSample()} dirty />)
    const toggle = await screen.findByRole('checkbox', { name: /Include saved current project/ })
    expect(toggle).toBeDisabled()
    fireEvent.change(screen.getByRole('combobox', { name: 'Tournament report' }), { target: { value: '' } })
  })

  it('reports request errors', async () => {
    requestMock.mockRejectedValueOnce(new Error('offline'))
    render(<SeasonPanel session={session} project={cloneSample()} dirty={false} />)
    await waitFor(() => expect(screen.getByRole('alert')).toHaveTextContent('offline'))
  })
})
