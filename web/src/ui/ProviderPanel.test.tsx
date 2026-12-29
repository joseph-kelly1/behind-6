import { render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, describe, expect, it, vi } from 'vitest'
import { cloneSample } from '../sample.ts'
import type { Member, Session } from '../schema.ts'
import { ProviderPanel } from './ProviderPanel.tsx'

function json(data: unknown, status = 200) {
  return new Response(JSON.stringify(data), { status, headers: { 'Content-Type': 'application/json' } })
}

const policy = { ballDetection: true, rallySuggestions: true, playerUpload: false, playerExport: false }
const admin: Session = { mode: 'club', user: { id: 'admin-1', name: 'Admin', role: 'admin' }, club: { id: 'club-1', name: 'Harbor' }, owner: true, policy }
const coach: Session = { mode: 'club', user: { id: 'coach-1', name: 'Coach', role: 'coach' }, club: { id: 'club-1', name: 'Harbor' }, owner: false, policy }
const members: Member[] = [
  { id: 'admin-1', name: 'Admin', role: 'admin', owner: true, revoked: false },
  { id: 'coach-1', name: 'Coach', role: 'coach', owner: false, revoked: false },
]
const disabled = {
  enabled: false,
  tools: { summary: false, ambiguous_action_review: false, jersey_review: false },
  dataPermissions: { aggregate_stats: false, cropped_images: false, short_clips: false },
  matchBudgetCents: 0,
  tournamentBudgetCents: 0,
  monthlyBudgetCents: 0,
  provider: 'simulated',
  externalProvider: 'openai-responses',
  externalModel: 'gpt-6-luna',
  externalEstimateCents: 1,
  externalSummaryEnabled: false,
}
const enabled = {
  ...disabled,
  enabled: true,
  tools: { summary: true, ambiguous_action_review: false, jersey_review: false },
  dataPermissions: { aggregate_stats: true, cropped_images: false, short_clips: false },
  matchBudgetCents: 50,
  tournamentBudgetCents: 50,
  monthlyBudgetCents: 50,
}

function settingsBody(settings = disabled, grants: unknown[] = [], receipts: unknown[] = []) {
  return { settings, grants, receipts }
}

afterEach(() => vi.unstubAllGlobals())

describe('ProviderPanel', () => {
  it('shows loading and reports settings failures', async () => {
    let finish!: (response: Response) => void
    vi.stubGlobal('fetch', vi.fn(() => new Promise<Response>((resolve) => { finish = resolve })))
    render(<ProviderPanel session={admin} project={cloneSample()} members={members} dirty={false} />)
    expect(screen.getByRole('status')).toHaveTextContent('Loading provider settings')
    finish(json({}, 500))
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load provider settings')
  })

  it('lets an admin save independent switches and a coach grant', async () => {
    let settings = disabled
    let grants: unknown[] = []
    const fetcher = vi.fn(async (path: string, init?: RequestInit) => {
      if (path === '/api/providers/settings' && init?.method === 'PUT') {
        settings = JSON.parse(String(init.body))
        return json({ settings: { ...settings, provider: 'simulated', externalProvider: 'openai-responses', externalModel: 'gpt-6-luna', externalEstimateCents: 1 } })
      }
      if (path === '/api/providers/grants' && init?.method === 'PUT') {
        const grant = JSON.parse(String(init.body))
        grants = [grant]
        return json({ grant })
      }
      if (path === '/api/providers/settings') return json(settingsBody({ ...settings, provider: 'simulated', externalProvider: 'openai-responses', externalModel: 'gpt-6-luna', externalEstimateCents: 1 }, grants))
      return json({}, 404)
    })
    vi.stubGlobal('fetch', fetcher)
    const user = userEvent.setup()
    render(<ProviderPanel session={admin} project={cloneSample()} members={members} dirty={false} />)
    await user.click(await screen.findByRole('checkbox', { name: 'Enable simulated provider tools' }))
    await user.click(screen.getByRole('checkbox', { name: 'Match summary' }))
    await user.click(screen.getByRole('checkbox', { name: 'Aggregate statistics' }))
    await user.clear(screen.getByLabelText('Match limit in cents'))
    await user.type(screen.getByLabelText('Match limit in cents'), '50')
    await user.clear(screen.getByLabelText('Tournament limit in cents'))
    await user.type(screen.getByLabelText('Tournament limit in cents'), '50')
    await user.clear(screen.getByLabelText('Monthly limit in cents'))
    await user.type(screen.getByLabelText('Monthly limit in cents'), '50')
    await user.click(screen.getByRole('button', { name: 'Save provider settings' }))
    expect(await screen.findByRole('status')).toHaveTextContent('Provider settings saved')
    expect(settings).toMatchObject({ enabled: true, tools: { summary: true }, dataPermissions: { aggregate_stats: true }, matchBudgetCents: 50 })
    await user.click(screen.getByRole('button', { name: 'Save coach grant' }))
    await waitFor(() => expect(grants).toHaveLength(1))
    expect(grants[0]).toMatchObject({ memberId: 'coach-1', tool: 'summary', dataTypes: ['aggregate_stats'], maxCents: 50 })
  })

  it('runs only a granted tool and displays its receipt', async () => {
    const grant = { memberId: 'coach-1', tool: 'summary', dataTypes: ['aggregate_stats'], maxCents: 50, externalSummary: false }
    const fetcher = vi.fn(async (path: string) => {
      if (path === '/api/providers/settings') return json(settingsBody(enabled, [grant]))
      if (path === '/api/providers/check') return json({
        requestId: 'request-1', provider: 'simulated', model: null, result: 'Reviewed 10 rallies and 30 contacts.',
        details: {}, reservedCents: 30,
        receipt: { provider: 'simulated', estimatedCents: 30, actualCents: 12, dataTypes: ['aggregate_stats'] },
      })
      return json({}, 404)
    })
    vi.stubGlobal('fetch', fetcher)
    const user = userEvent.setup()
    render(<ProviderPanel session={coach} project={cloneSample()} members={members} dirty={false} />)
    await user.click(await screen.findByRole('button', { name: 'Run simulated check' }))
    expect(await screen.findByText(/Reviewed 10 rallies and 30 contacts/)).toBeInTheDocument()
    expect(fetcher).toHaveBeenCalledWith('/api/providers/check', expect.objectContaining({ method: 'POST' }))
    expect(await screen.findByText(/Simulated check finished/)).toHaveTextContent('no network request')
  })

  it('blocks checks while edits are unsaved', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => path === '/api/providers/settings'
      ? json(settingsBody(enabled, [{ memberId: 'coach-1', tool: 'summary', dataTypes: ['aggregate_stats'], maxCents: 50 }]))
      : json({ detail: 'budget cap reached' }, 409)))
    render(<ProviderPanel session={coach} project={cloneSample()} members={members} dirty />)
    expect(await screen.findByText(/Save project edits before running a check/)).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Run simulated check' })).toBeDisabled()
  })

  it('shows a server error when the current budget refuses a check', async () => {
    vi.stubGlobal('fetch', vi.fn(async (path: string) => path === '/api/providers/settings'
      ? json(settingsBody(enabled, [{ memberId: 'coach-1', tool: 'summary', dataTypes: ['aggregate_stats'], maxCents: 50 }]))
      : json({ detail: 'budget cap reached' }, 409)))
    const user = userEvent.setup()
    render(<ProviderPanel session={coach} project={cloneSample()} members={members} dirty={false} />)
    await user.click(await screen.findByRole('button', { name: 'Run simulated check' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('budget cap reached')
  })
})
