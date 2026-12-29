import { request } from './api.ts'
import type { Point, Side } from './schema.ts'

export type SeasonFilters = {
  team: string
  tournament: string
  opponent: string
  dateFrom: string
  dateTo: string
  player: string
  sets: 'all' | 'complete'
}

export const NO_FILTERS: SeasonFilters = { team: '', tournament: '', opponent: '', dateFrom: '', dateTo: '', player: '', sets: 'all' }

export type Measure = {
  key: string
  label: string
  kind: 'count' | 'rate' | 'hitting' | 'average'
  numerator: number
  denominator: number | null
  display: string | null
}

export type CourtPathRow = {
  matchId: string
  setId: string
  rallyId: string
  contactId: string
  skill: 'attack' | 'serve'
  outcome: string
  origin: Point | null
  end: Point | null
  near: Side
}

export type SeasonAnalysis = {
  teams: Array<{ key: string; name: string; names: string[]; matches: number }>
  tournaments: string[]
  opponents: Array<{ key: string; name: string | null }>
  playerOptions: Array<{ key: string; name: string }>
  entries: Array<{ matchKey: string; name: string; playedAt: string | null }>
  matches: Array<{
    matchId: string
    name: string
    playedAt: string | null
    side: Side | null
    ourName: string | null
    opponent: string | null
    rubricVersion: string
    sets: number
  }>
  counts: { matches: number; sets: number; rallies: number; unknownDates: number }
  warnings: string[]
  team: Measure[] | null
  players: Array<{ playerKey: string; name: string; label: string; number: string; matches: number; measures: Measure[] }>
  matchRows: Array<{ matchId: string; name: string; playedAt: string | null; opponent: string | null; measures: Measure[] }>
  court: { paths: CourtPathRow[]; counts: Record<'attack' | 'serve', { mapped: number; unmapped: number }> }
}

export type SeasonPlays = {
  key: string
  label: string
  matches: Array<{
    matchId: string
    name: string
    sourceName: string | null
    playedAt: string | null
    rallies: Array<{ setId: string; setName: string; number: number; rallyId: string; numerator: number; denominator: number | null }>
  }>
}

function query(filters: SeasonFilters, extra: Record<string, string> = {}): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries({ ...filters, ...extra })) {
    if (value && !(key === 'sets' && value === 'all')) params.set(key, value)
  }
  const text = params.toString()
  return text ? `?${text}` : ''
}

export async function getSeasonAnalysis(filters: SeasonFilters): Promise<SeasonAnalysis> {
  return (await request(`/api/season/analysis${query(filters)}`)) as SeasonAnalysis
}

export async function getSeasonPlays(filters: SeasonFilters, measure: string, of: string): Promise<SeasonPlays> {
  return (await request(`/api/season/plays${query(filters, { measure, of })}`)) as SeasonPlays
}

export function seasonCsvUrl(filters: SeasonFilters): string {
  return `/api/season/export.csv${query(filters)}`
}

export async function setSeasonDate(matchKey: string, playedAt: string | null): Promise<void> {
  await request('/api/season/date', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ matchKey, playedAt }),
  })
}

export function measureText(measure: Measure): string {
  if (measure.denominator === null) return String(measure.numerator)
  return `${measure.display ?? 'Not available'} (${measure.numerator}/${measure.denominator})`
}
