import { ApiError, request } from './api.ts'

export type Permission = 'allowed' | 'not_allowed' | 'not_recorded'
export type DeletionScope = 'playback' | 'reels' | 'film'

export type FootageRecord = {
  name: string
  recordedOn: string | null
  teamReview: Permission
  modelImprovement: Permission
  publicDemo: Permission
  consentNote?: string
  keepUntil: string | null
}

export type Film = FootageRecord & {
  videoId: string
  synthetic: boolean
  importedAt: string | null
  daysOverdue: number | null
  originalBytes: number | null
  playbackBytes: number | null
  missingOriginal: boolean
  missingPlayback: boolean
  sets: Array<{ id: string; name: string }>
  reels: Array<{ reelId: string; name: string }>
  deletionPending: DeletionScope | null
}

export type DeletionPreview = {
  videoId: string
  scope: DeletionScope
  files: Array<{ path: string; bytes: number }>
  bytes: number
  reels: number
  jobs: Array<{ id: string }>
  trackedRallies?: number
  positionEntries?: number
  sets: Array<{ id: string; name: string }>
  stays: string[]
  blocked: string | null
  digest: string
}

const JSON_HEADERS = { 'Content-Type': 'application/json' }

function url(videoId: string, rest = ''): string {
  return `/api/footage/${encodeURIComponent(videoId)}${rest}`
}

export async function listFootage(): Promise<Film[]> {
  const body = await request('/api/footage') as { films?: Film[] }
  return body.films ?? []
}

export async function saveFootage(videoId: string, record: Partial<FootageRecord>): Promise<void> {
  await request(url(videoId), { method: 'PATCH', headers: JSON_HEADERS, body: JSON.stringify(record) })
}

export async function previewDeletion(videoId: string, scope: DeletionScope): Promise<DeletionPreview> {
  return await request(url(videoId, `/deletion-preview?scope=${scope}`)) as DeletionPreview
}

export async function deleteFootage({ videoId, scope, digest }: DeletionPreview): Promise<void> {
  await request(url(videoId), { method: 'DELETE', headers: JSON_HEADERS, body: JSON.stringify({ videoId, scope, digest }) })
}

export async function rebuildPlayback(videoId: string): Promise<void> {
  await request(url(videoId, '/rebuild-playback'), { method: 'POST' })
}

/** A relinked film keeps the old film's team review restriction. */
export async function carryRestriction(videoId: string, from: string): Promise<void> {
  await request(url(videoId, '/carry-restriction'), { method: 'POST', headers: JSON_HEADERS, body: JSON.stringify({ from }) })
}

export function footageError(caught: unknown, fallback: string): string {
  const body = caught instanceof ApiError ? caught.body : null
  const detail = body && typeof body === 'object' && 'detail' in body ? body.detail : null
  return typeof detail === 'string' ? detail : fallback
}
