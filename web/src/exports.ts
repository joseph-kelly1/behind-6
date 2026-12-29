import { ApiError, request } from './api.ts'
import type { ClipMode, ClipSource } from './domain/exports.ts'

export type ReelRequest = {
  kind: 'reel'
  setId: string
  mode: ClipMode
  sources: ClipSource[]
  before: number
  after: number
  name?: string
}

export type Job = {
  id: string
  kind: 'reel' | 'suggestions'
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
  progress: number
  error: string | null
  cancelRequested: boolean
  request: ReelRequest
}

export type LibraryReel = {
  reelId: string
  name: string
  url: string
  manifestUrl: string
  createdAt: string | null
  mode: ClipMode | null
  before: number | null
  after: number | null
  sourceIds: ClipSource[]
  /** null when the reel does not record its source rallies. */
  outOfDate: boolean | null
  note: string | null
  canRebuild: boolean
  canDelete: boolean
}

function post(path: string, body?: unknown): Promise<unknown> {
  return request(path, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  })
}

export async function getReelJobs(): Promise<Job[]> {
  const body = (await request('/api/jobs')) as { jobs: Job[] }
  return body.jobs.filter((job) => job.kind === 'reel')
}

export async function getLibrary(): Promise<LibraryReel[]> {
  return ((await request('/api/reels')) as { reels: LibraryReel[] }).reels
}

export async function queueReel(input: ReelRequest | { kind: 'reel'; rebuildOf: string }): Promise<Job & { skipped: number }> {
  return (await post('/api/jobs', input)) as Job & { skipped: number }
}

export async function cancelJob(id: string): Promise<void> {
  await post(`/api/jobs/${encodeURIComponent(id)}/cancel`)
}

export async function deleteReel(id: string): Promise<void> {
  await request(`/api/reels/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

export function errorText(error: unknown, fallback: string): string {
  if (error instanceof ApiError) {
    const detail = (error.body as { detail?: unknown } | null)?.detail
    if (typeof detail === 'string') return detail
  }
  return fallback
}
