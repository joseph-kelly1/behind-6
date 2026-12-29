import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { ProposalQueue } from './ProposalQueue.tsx'
import { cloneSample } from '../sample.ts'

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
}

afterEach(() => vi.unstubAllGlobals())

describe('ProposalQueue', () => {
  it('warns about a confirmed rally and accepts from the keyboard with consent', async () => {
    const project = cloneSample()
    const set = project.sets[0]!
    const proposal = {
      id: 'sug_1', setId: set.id, camera: 'unlabeled', proposed: { time: set.rallies[0]!.start + 1, skill: 'attack', team: 'home', playerId: set.homeLineup[0] },
      final: null, confidence: 0.5, status: 'open', decidedBy: null, rallyId: set.rallies[0]!.id, note: null, disagreements: [], contactMissing: false,
    }
    const sent: Array<Record<string, unknown>> = []
    vi.stubGlobal('fetch', vi.fn(async (path: string, init?: RequestInit) => {
      if (path.startsWith('/api/proposals?')) return json({ proposals: [proposal], lastDecisionId: null })
      if (path === '/api/proposals/metrics') return json({ rows: [], target: 0.9, minimumReviewed: 20 })
      sent.push(JSON.parse(String(init?.body)))
      return json({ detail: 'Someone already decided this suggestion' }, 409)
    }))
    const user = userEvent.setup()
    render(<ProposalQueue project={project} currentSet={set} dirty={false} observations={null} onProject={vi.fn()} />)
    const card = await screen.findByRole('article')
    expect(screen.getByText(/Accepting returns it to unconfirmed/)).toBeInTheDocument()
    card.focus()
    await user.keyboard('a')
    expect(await screen.findByRole('alert')).toHaveTextContent('already decided')
    expect(sent[0]).toMatchObject({ decision: 'accept', reopenRally: true, team: 'home', revision: project.revision })
  })
})
