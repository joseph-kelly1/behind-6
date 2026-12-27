import { request } from './api.ts'

export type TrackingSwitches = {
  playerTracking: boolean
  jerseyReading: boolean
  skillSuggestions: boolean
}

export type TrackingResponse = {
  tracks: Array<{ id: number; frames: number[]; jersey: string | null; playerId: string | null; jerseyEvidence: Record<string, number> }>
  resets: Array<{ frame: number; previousTrackId: number; newTrackId: number; reason: string }>
  suggestions: Array<{ eventId: string; skill: string; playerId: string; time: number; confidence: number; status: string }>
  evaluation: { perSkill: Record<string, { suggested: number; truePositive: number; falsePositive: number; labeledEvents: number; precision: number | null; coverage: number | null; misses: number }> }
  identityEvaluation: { labeledTracks: number; identified: number; truePositive: number; falsePositive: number; precision: number | null; coverage: number | null; misses: number }
  notices?: string[]
  reviewOnly: true
}

export async function getTrackingSettings(): Promise<TrackingSwitches> {
  const result = await request('/api/tracking/settings') as { enabled: TrackingSwitches }
  return result.enabled
}

export async function saveTrackingSettings(enabled: TrackingSwitches): Promise<TrackingSwitches> {
  const result = await request('/api/tracking/settings', {
    method: 'PATCH', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ enabled }),
  }) as { enabled: TrackingSwitches }
  return result.enabled
}

export async function getTrackingFixtures(): Promise<Array<Record<string, unknown>>> {
  const result = await request('/api/tracking/fixtures') as { fixtures: Array<Record<string, unknown>> }
  return result.fixtures
}

export async function evaluateTracking(fixture: unknown): Promise<TrackingResponse> {
  return await request('/api/tracking/evaluate', {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(fixture),
  }) as TrackingResponse
}
