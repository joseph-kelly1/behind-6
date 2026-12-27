import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { TrackingPanel } from './TrackingPanel.tsx'
import { cloneSample } from '../sample.ts'
import type { Session } from '../schema.ts'

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
}

const admin: Session = { mode: 'local', user: null, club: null, owner: true, policy: { ballDetection: false, rallySuggestions: false, playerUpload: false, playerExport: false } }

afterEach(() => vi.unstubAllGlobals())

describe('TrackingPanel', () => {
  it('loads a fictional example and renders skill precision, coverage, and misses', async () => {
    const fetcher = vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/tracking/settings' && !init?.method) return json({ enabled: { playerTracking: true, jerseyReading: true, skillSuggestions: true } })
      if (path === '/api/tracking/fixtures') return json({ fixtures: [{ id: 'fictional-clean', frames: [], labels: [], players: [{ id: 'p1', name: 'Ari', number: '7' }] }] })
      if (path === '/api/tracking/evaluate') return json({
        reviewOnly: true,
        tracks: [{ id: 1, frames: [0], jersey: '7', playerId: 'p1', jerseyEvidence: { '7': 0.8 } }], resets: [],
        suggestions: [{ eventId: 'e1', skill: 'attack', playerId: 'p1', time: 1, confidence: 0.9, status: 'provisional' }], notices: [],
        identityEvaluation: { labeledTracks: 1, identified: 1, truePositive: 1, falsePositive: 0, precision: 1, coverage: 1, misses: 0 },
        evaluation: { perSkill: { attack: { suggested: 1, truePositive: 1, falsePositive: 0, labeledEvents: 1, precision: 1, coverage: 1, misses: 0 } } },
      })
      return json({}, 404)
    })
    vi.stubGlobal('fetch', fetcher)
    const project = cloneSample()
    const user = userEvent.setup()
    render(<TrackingPanel session={admin} project={project} currentSet={project.sets[0]!} dirty={false} />)
    await user.click(await screen.findByRole('button', { name: 'Load fictional example' }))
    await user.click(screen.getByRole('button', { name: 'Evaluate observations' }))
    expect(await screen.findByRole('heading', { name: 'Skill evaluation' })).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'Player identity evaluation' })).toBeInTheDocument()
    expect(screen.getByText(/attack, player Ari/)).toBeInTheDocument()
    expect(screen.getAllByText('100.0%')).toHaveLength(4)
    expect(fetcher).toHaveBeenCalledWith('/api/tracking/evaluate', expect.objectContaining({ method: 'POST' }))
    await user.click(screen.getByText('Observation JSON input'))
    await user.type(screen.getByLabelText('Observation data'), ' ')
    expect(screen.queryByRole('heading', { name: 'Skill evaluation' })).not.toBeInTheDocument()
  })

  it('imports a JSON file and reports malformed pasted JSON', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => path === '/api/tracking/settings'
      ? json({ enabled: { playerTracking: true, jerseyReading: true, skillSuggestions: true } })
      : json({})))
    const project = cloneSample()
    render(<TrackingPanel session={admin} project={project} currentSet={project.sets[0]!} dirty={false} />)
    const file = new File(['{"frames":[]}'], 'observations.json', { type: 'application/json' })
    fireEvent.change(await screen.findByLabelText('Observation JSON file'), { target: { files: [file] } })
    await waitFor(() => expect(screen.getByLabelText('Observation data')).toHaveValue('{"frames":[]}'))
    const input = screen.getByLabelText('Observation data')
    fireEvent.change(input, { target: { value: '{' } })
    await userEvent.click(screen.getByRole('button', { name: 'Evaluate observations' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('not valid JSON')
  })
})
