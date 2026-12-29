import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { FootagePanel } from './FootagePanel.tsx'

function json(data: unknown) {
  return new Response(JSON.stringify(data), { status: 200, headers: { 'Content-Type': 'application/json' } })
}

afterEach(() => vi.unstubAllGlobals())

const film = {
  videoId: 'vid_1', name: 'League final', synthetic: false, importedAt: '2026-03-01T00:00:00Z', recordedOn: null,
  teamReview: 'allowed', modelImprovement: 'not_recorded', publicDemo: 'not_recorded', keepUntil: null,
  daysOverdue: null, originalBytes: 2048, playbackBytes: 1024, missingOriginal: false, missingPlayback: false,
  sets: [{ id: 'set-1', name: 'Set 1' }], reels: [], deletionPending: null,
}

describe('FootagePanel', () => {
  it('shows what goes and what stays before it sends the digest', async () => {
    const sent: unknown[] = []
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/footage') return json({ films: [film] })
      if (path.includes('deletion-preview')) {
        return json({
          videoId: 'vid_1', scope: 'film', files: [{ path: 'media/vid_1/source.mp4', bytes: 2048 }], bytes: 2048,
          reels: 0, jobs: [], sets: film.sets, stays: ['Tagged contacts, scores and edit history stay.'],
          blocked: null, digest: 'abc',
        })
      }
      sent.push(JSON.parse(String(init?.body)))
      return json({})
    }))
    const user = userEvent.setup()
    render(<FootagePanel admin revision={1} />)
    await user.click(await screen.findByRole('button', { name: 'Delete film' }))
    expect(screen.getByText('media/vid_1/source.mp4 (2 KB)')).toBeInTheDocument()
    expect(screen.getByText(/scores and edit history stay/)).toBeInTheDocument()
    expect(sent).toEqual([])
    await user.click(screen.getByRole('button', { name: 'Delete these files' }))
    expect(sent).toEqual([{ videoId: 'vid_1', scope: 'film', digest: 'abc' }])
  })

  it('offers no changes to someone who is not an admin', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => json({ films: [film] })))
    render(<FootagePanel admin={false} revision={1} />)
    expect(await screen.findByText('League final')).toBeInTheDocument()
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })
})
