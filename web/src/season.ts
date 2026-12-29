import { request } from './api.ts'

export type SeasonPlayer = {
  playerKey: string
  name: string
  team: string
  matches: number
  stats: Record<string, number | null>
  identitySources: Array<{ matchId: string; side: 'home' | 'away'; playerId: string }>
}

export type SeasonSet = { setId: string; name: string; homeScore: number; awayScore: number; complete: boolean; conflicts: string[] }
export type SeasonMatch = {
  id: string
  matchKey: string
  sourceName: string | null
  name: string
  playedAt: string | null
  complete: boolean
  sets: SeasonSet[]
}
export type SeasonReport = {
  matches: SeasonMatch[]
  players: SeasonPlayer[]
  totals: { homeWins: number; awayWins: number; sets: number; homePoints: number; awayPoints: number }
  matchCount: number
  rubricVersions?: string[]
}
export type SeasonState = { tournaments: Array<{ name: string; report: SeasonReport }>; report: SeasonReport; matchCount: number }
export type SeasonBundle = { format: 'behind6-season'; version: 1; entries: unknown[]; aliases: Record<string, string> }
export type ImportResult = SeasonState & { imported: string[]; updated: string[]; skipped: string[] }

export async function getSeason(): Promise<SeasonState> {
  return (await request('/api/season')) as SeasonState
}

export async function importSeason(input: {
  tournament: string
  imports: Array<{ project: unknown; sourceName: string; matchKey?: string }>
  updateCurrentProject?: boolean
  playerAliases?: Record<string, string | null>
}): Promise<ImportResult> {
  return (await request('/api/season/import', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })) as ImportResult
}

export async function exportSeason(): Promise<SeasonBundle> {
  return (await request('/api/season/export', { method: 'POST' })) as SeasonBundle
}

export async function restoreSeason(bundle: unknown): Promise<SeasonState> {
  return (await request('/api/season/restore', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(bundle),
  })) as SeasonState
}
