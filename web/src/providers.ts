import { request } from './api.ts'

export type ProviderTool = 'summary' | 'ambiguous_action_review' | 'jersey_review'
export type ProviderDataType = 'aggregate_stats' | 'cropped_images' | 'short_clips'

export type ProviderSettings = {
  enabled: boolean
  tools: Record<ProviderTool, boolean>
  dataPermissions: Record<ProviderDataType, boolean>
  matchBudgetCents: number
  tournamentBudgetCents: number
  monthlyBudgetCents: number
  provider: 'simulated'
  externalProvider: 'openai-responses'
  externalModel: string
  externalEstimateCents: number | null
  externalSummaryEnabled: boolean
}

export type ProviderGrant = {
  memberId: string
  tool: ProviderTool
  dataTypes: ProviderDataType[]
  maxCents: number
  externalSummary: boolean
}

export type ProviderReceipt = {
  id: string
  memberId: string
  tool: ProviderTool
  setId: string
  state: string
  reservedCents: number
  actualCents: number | null
  createdAt: string
  receipt: { provider: string; model?: string | null; estimatedCents: number; actualCents?: number | null; dataTypes: string[] } | null
}

export type ProviderSettingsResponse = {
  settings: ProviderSettings
  grants: ProviderGrant[]
  receipts: ProviderReceipt[]
}

export type ProviderCheckResponse = {
  requestId: string
  provider: string
  model: string | null
  result: string
  details: Record<string, unknown>
  receipt: { provider: string; estimatedCents: number; actualCents: number; dataTypes: string[] }
  reservedCents: number
}

export const DEFAULT_PROVIDER_SETTINGS: ProviderSettings = {
  enabled: false,
  tools: { summary: false, ambiguous_action_review: false, jersey_review: false },
  dataPermissions: { aggregate_stats: false, cropped_images: false, short_clips: false },
  matchBudgetCents: 0,
  tournamentBudgetCents: 0,
  monthlyBudgetCents: 0,
  provider: 'simulated',
  externalProvider: 'openai-responses',
  externalModel: 'gpt-6-luna',
  externalEstimateCents: null,
  externalSummaryEnabled: false,
}

export async function getProviderSettings(): Promise<ProviderSettingsResponse> {
  return await request('/api/providers/settings') as ProviderSettingsResponse
}

export async function saveProviderSettings(settings: ProviderSettings): Promise<ProviderSettings> {
  const result = await request('/api/providers/settings', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      enabled: settings.enabled,
      tools: settings.tools,
      dataPermissions: settings.dataPermissions,
      matchBudgetCents: settings.matchBudgetCents,
      tournamentBudgetCents: settings.tournamentBudgetCents,
      monthlyBudgetCents: settings.monthlyBudgetCents,
      externalSummaryEnabled: settings.externalSummaryEnabled,
    }),
  }) as { settings: ProviderSettings }
  return result.settings
}

export async function saveProviderGrant(grant: ProviderGrant): Promise<ProviderGrant> {
  const result = await request('/api/providers/grants', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(grant),
  }) as { grant: ProviderGrant }
  return result.grant
}

export async function revokeProviderGrant(memberId: string, tool: ProviderTool): Promise<void> {
  await request(`/api/providers/grants/${encodeURIComponent(memberId)}/${encodeURIComponent(tool)}`, { method: 'DELETE' })
}

export async function runProviderCheck(input: { tool: ProviderTool; setId: string; rallyId?: string; provider?: 'simulated' | 'openai'; confirmedModel?: string; confirmedMaxCents?: number }): Promise<ProviderCheckResponse> {
  return await request('/api/providers/check', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  }) as ProviderCheckResponse
}
