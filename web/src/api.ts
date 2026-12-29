import {
  CalibrateSchema,
  ClubListSchema,
  CorrectionListSchema,
  CorrectionSchema,
  MemberListSchema,
  MemberSchema,
  parseHistoryList,
  parseMatchReport,
  parseProject,
  parseSession,
  PlaylistListSchema,
  PlaylistSchema,
  PolicySchema,
  ReelSchema,
  ReportSchema,
  SuggestionsSchema,
  TimingSchema,
  VideoImportSchema,
  type ClubSummary,
  type Correction,
  type HistoryList,
  type MatchReport,
  type Member,
  type Playlist,
  type Policy,
  type Project,
  type ReelResult,
  type Report,
  type Role,
  type Session,
  type Side,
  type Suggestions,
  type Timing,
  type VideoImport,
} from './schema.ts'

export class ApiError extends Error {
  status: number
  body: unknown

  constructor(message: string, status: number, body: unknown) {
    super(message)
    this.status = status
    this.body = body
  }
}

async function readBody(response: Response): Promise<unknown> {
  const text = await response.text()
  if (!text) {
    return null
  }
  try {
    return JSON.parse(text) as unknown
  } catch {
    return text
  }
}

export async function request(path: string, init?: RequestInit): Promise<unknown> {
  const response = await fetch(path, { credentials: 'same-origin', ...init })
  const body = await readBody(response)
  if (!response.ok) {
    throw new ApiError(`Request failed for ${path}`, response.status, body)
  }
  return body
}

async function requestBlob(path: string): Promise<Blob> {
  const response = await fetch(path, { credentials: 'same-origin' })
  if (!response.ok) {
    const body = await readBody(response)
    throw new ApiError(`Request failed for ${path}`, response.status, body)
  }
  return response.blob()
}

export async function probeApi(): Promise<boolean> {
  try {
    const response = await fetch('/api/project', { method: 'GET', credentials: 'same-origin' })
    return response.ok
  } catch {
    return false
  }
}

export async function getSession(): Promise<Session> {
  return parseSession(await request('/api/session'))
}

export async function setupClub(input: { clubName: string; name: string; password: string }): Promise<Session> {
  return parseSession(
    await request('/api/club/setup', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(input),
    }),
  )
}

export async function loginClub(input: { clubId: string; name: string; password: string }): Promise<Session> {
  return parseSession(
    await request('/api/login', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(input),
    }),
  )
}

export async function logoutClub(): Promise<void> {
  await request('/api/logout', { method: 'POST' })
}

export async function getClubs(): Promise<ClubSummary[]> {
  return ClubListSchema.parse(await request('/api/clubs')).clubs
}

export async function createClub(input: { clubName: string; name: string; password: string }): Promise<ClubSummary> {
  const body = await request('/api/clubs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(input),
  })
  return ClubListSchema.shape.clubs.element.parse(body)
}

export async function getMembers(): Promise<Member[]> {
  return MemberListSchema.parse(await request('/api/members')).members
}

export async function createMember(input: { name: string; password: string; role: Role }): Promise<Member> {
  return MemberSchema.parse(
    await request('/api/members', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(input),
    }),
  )
}

export async function patchMember(
  id: string,
  patch: { name?: string; role?: Role; password?: string; revoked?: boolean },
): Promise<Member> {
  return MemberSchema.parse(
    await request(`/api/members/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),
  )
}

export async function transferClub(memberId: string): Promise<void> {
  await request('/api/club/transfer', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ memberId }),
  })
}

export async function patchPolicy(patch: Partial<Policy>): Promise<Policy> {
  return PolicySchema.parse(
    await request('/api/policy', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(patch),
    }),
  )
}

export async function getPlaylists(): Promise<Playlist[]> {
  return PlaylistListSchema.parse(await request('/api/playlists')).playlists
}

export async function postPlaylist(input: {
  name: string
  videoId: string
  intervals: Array<{ id: string; start: number; end: number }>
  before: number
  after: number
}): Promise<Playlist> {
  return PlaylistSchema.parse(
    await request('/api/playlists', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(input),
    }),
  )
}

export async function deletePlaylist(id: string): Promise<void> {
  await request(`/api/playlists/${encodeURIComponent(id)}`, { method: 'DELETE' })
}

export async function getCorrections(): Promise<Correction[]> {
  return CorrectionListSchema.parse(await request('/api/corrections')).corrections
}

export async function postCorrection(input: { rallyId: string; note: string; patch?: unknown }): Promise<Correction> {
  return CorrectionSchema.parse(
    await request('/api/corrections', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(input),
    }),
  )
}

export async function patchCorrection(id: string, status: 'accepted' | 'rejected'): Promise<Correction> {
  return CorrectionSchema.parse(
    await request(`/api/corrections/${encodeURIComponent(id)}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ status }),
    }),
  )
}

export function exportCsvUrl(query: { setId?: string; rotationTeam?: Side; rotation?: number } = {}): string {
  const params = new URLSearchParams()
  if (query.setId) params.set('setId', query.setId)
  params.set('rotationTeam', query.rotationTeam ?? 'home')
  if (query.rotation) params.set('rotation', String(query.rotation))
  return `/api/export.csv?${params.toString()}`
}

export function backupUrl(includeMedia: boolean): string {
  return `/api/backup?includeMedia=${includeMedia ? 'true' : 'false'}`
}

export async function downloadApiFile(path: string, filename: string): Promise<void> {
  const blob = await requestBlob(path)
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

export async function postRestore(file: File, revision: number): Promise<Project> {
  const data = new FormData()
  data.set('file', file)
  data.set('revision', String(revision))
  return parseProject(await request('/api/restore', { method: 'POST', body: data }))
}

export async function getProject(): Promise<Project> {
  return parseProject(await request('/api/project'))
}

export async function putProject(project: Project): Promise<Project> {
  return parseProject(
    await request('/api/project', {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(project),
    }),
  )
}

export async function getReport(setId: string): Promise<Report> {
  return ReportSchema.parse(await request(`/api/report?setId=${encodeURIComponent(setId)}`))
}

export async function getMatchReport(query: {
  setId?: string
  rotationTeam?: Side
  rotation?: number
} = {}): Promise<MatchReport> {
  const params = new URLSearchParams()
  if (query.setId) params.set('setId', query.setId)
  params.set('rotationTeam', query.rotationTeam ?? 'home')
  if (query.rotation) params.set('rotation', String(query.rotation))
  const suffix = params.toString()
  return parseMatchReport(await request(`/api/match-report${suffix ? `?${suffix}` : ''}`))
}

export async function getHistory(): Promise<HistoryList> {
  return parseHistoryList(await request('/api/history'))
}

export async function getHistoryRevision(revision: number): Promise<Project> {
  return parseProject(await request(`/api/history/${encodeURIComponent(String(revision))}`))
}

export async function postVideo(file: File): Promise<VideoImport> {
  const data = new FormData()
  data.set('file', file)
  return VideoImportSchema.parse(await request('/api/video', { method: 'POST', body: data }))
}

export function videoUrl(videoId: string): string {
  return `/api/video/${encodeURIComponent(videoId)}`
}

export async function getTiming(videoId: string): Promise<Timing> {
  return TimingSchema.parse(await request(`/api/video/${encodeURIComponent(videoId)}/timing`))
}

export async function postSuggestions(videoId: string, file?: File, padding = 0): Promise<Suggestions> {
  const data = new FormData()
  data.set('videoId', videoId)
  if (file) {
    data.set('file', file)
  }
  if (padding > 0) {
    data.set('padding', String(padding))
  }
  return SuggestionsSchema.parse(await request('/api/suggestions', { method: 'POST', body: data }))
}

export async function postReel(input: {
  videoId: string
  intervals: Array<{ id: string; start: number; end: number }>
  before: number
  after: number
}): Promise<ReelResult> {
  return ReelSchema.parse(
    await request('/api/reel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(input),
    }),
  )
}

export async function postCalibrate(corners: Array<[number, number]>, point: [number, number]): Promise<{ x: number; y: number }> {
  return CalibrateSchema.parse(
    await request('/api/calibrate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ corners, point }),
    }),
  )
}
