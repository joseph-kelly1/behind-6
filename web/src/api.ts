import {
  CalibrateSchema,
  parseHistoryList,
  parseMatchReport,
  parseProject,
  ReelSchema,
  ReportSchema,
  SuggestionsSchema,
  TimingSchema,
  VideoImportSchema,
  type HistoryList,
  type MatchReport,
  type Project,
  type ReelResult,
  type Report,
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

async function request(path: string, init?: RequestInit): Promise<unknown> {
  const response = await fetch(path, init)
  const body = await readBody(response)
  if (!response.ok) {
    throw new ApiError(`Request failed for ${path}`, response.status, body)
  }
  return body
}

export async function probeApi(): Promise<boolean> {
  try {
    const response = await fetch('/api/project', { method: 'GET' })
    return response.ok
  } catch {
    return false
  }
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

export async function postSuggestions(videoId: string, file?: File): Promise<Suggestions> {
  const data = new FormData()
  data.set('videoId', videoId)
  if (file) {
    data.set('file', file)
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
