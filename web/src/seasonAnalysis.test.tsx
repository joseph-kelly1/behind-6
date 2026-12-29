import { fireEvent, render, screen, within } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { getSeasonAnalysis, measureText, NO_FILTERS, seasonCsvUrl, type Measure, type SeasonAnalysis } from './seasonAnalysis.ts'
import { SeasonAnalysisPanel } from './ui/SeasonAnalysisPanel.tsx'
import { SeasonCourtMap } from './ui/SeasonCourtMap.tsx'

const { requestMock } = vi.hoisted(() => ({ requestMock: vi.fn() }))
vi.mock('./api.ts', async (importOriginal) => {
  const actual = await importOriginal<typeof import('./api.ts')>()
  return { ...actual, request: requestMock }
})

const sideOut: Measure = { key: 'sideOutRate', label: 'Side-out rate', kind: 'rate', numerator: 3, denominator: 5, display: '0.600' }
const report: SeasonAnalysis = {
  teams: [{ key: 'north shore', name: 'North Shore', names: ['North Shore', 'north  shore'], matches: 1 }],
  tournaments: ['Cup'],
  opponents: [{ key: '?unknown', name: null }],
  playerOptions: [],
  entries: [{ matchKey: 'game-a', name: 'Home match', playedAt: null }],
  matches: [{ matchId: 'm1', name: 'Home match', playedAt: null, side: 'home', ourName: 'North Shore', opponent: null, rubricVersion: 'club-1', sets: 1 }],
  counts: { matches: 1, sets: 1, rallies: 5, unknownDates: 0 },
  warnings: [],
  team: [sideOut],
  players: [],
  matchRows: [],
  court: {
    paths: [{ matchId: 'm1', setId: 's', rallyId: 'r', contactId: 'c', skill: 'attack', outcome: 'kill', origin: { x: 4, y: 7 }, end: { x: 4, y: 14 }, near: 'away' }],
    counts: { attack: { mapped: 1, unmapped: 2 }, serve: { mapped: 0, unmapped: 0 } },
  },
}

beforeEach(() => {
  requestMock.mockReset()
  requestMock.mockImplementation(async (path: string) => path.startsWith('/api/season/plays')
    ? { key: 'sideOutRate', label: 'Side-out rate', matches: [{ matchId: 'm1', name: 'Home match', sourceName: null, playedAt: null,
      rallies: [{ setId: 's', setName: 'Set 1', number: 4, rallyId: 'r4', numerator: 1, denominator: 1 }] }] }
    : report)
})

describe('season analysis API', () => {
  it('sends only the filters that are set', async () => {
    await getSeasonAnalysis(NO_FILTERS)
    expect(requestMock).toHaveBeenLastCalledWith('/api/season/analysis')
    expect(seasonCsvUrl({ ...NO_FILTERS, team: 'north shore', sets: 'complete' })).toBe('/api/season/export.csv?team=north+shore&sets=complete')
  })

  it('shows an empty denominator as not available', () => {
    expect(measureText({ ...sideOut, numerator: 0, denominator: 0, display: null })).toBe('Not available (0/0)')
  })
})

describe('SeasonCourtMap', () => {
  it('draws a path with an estimated point dashed and says how many there are', () => {
    const [path] = report.court.paths
    const estimated = { ...path!, contactId: 'e', origin: { x: 4, y: 7, estimated: true } }
    render(<SeasonCourtMap court={{ ...report.court, paths: [path!, estimated] }} />)
    const lines = screen.getAllByTestId('season-path').map((item) => item.querySelector('line')?.getAttribute('stroke-dasharray'))
    expect(lines).toEqual([null, '7 5'])
    expect(screen.getByText('1 path uses an estimated point and is dashed.', { exact: false })).toBeInTheDocument()
  })
})

describe('SeasonAnalysisPanel', () => {
  it('lists matches, plays and the turned court path once a team is chosen', async () => {
    render(<SeasonAnalysisPanel canEdit={false} canExport={false} version={1} />)
    fireEvent.change(await screen.findByRole('combobox', { name: 'Our team' }), { target: { value: 'north shore' } })
    expect(await screen.findByText(/These spellings count as one team/)).toBeInTheDocument()
    expect(screen.queryByText('Download season CSV')).not.toBeInTheDocument()
    expect(screen.queryByText('Match dates')).not.toBeInTheDocument()
    expect(screen.getByText('1 mapped, 2 unmapped.', { exact: false })).toBeInTheDocument()
    // The away end is turned around, so x 4 and y 7 lands right of the net.
    expect(screen.getByTestId('season-path').querySelector('line')?.getAttribute('x1')).toBe('400')
    fireEvent.click(screen.getByRole('button', { name: 'Show plays for Side-out rate' }))
    const plays = await screen.findByRole('region', { name: 'Contributing plays' })
    expect(within(plays).getByText(/open the match backup/)).toBeInTheDocument()
    expect(within(plays).getByText(/rally 4/)).toBeInTheDocument()
  })
})
