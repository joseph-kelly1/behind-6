import { z } from 'zod'
import { request } from './api.ts'

const PointSchema = z.object({ x: z.number(), y: z.number() })
const AnchorSchema = z.object({ time: z.number(), x: z.number(), y: z.number() })
/** [film seconds, court x, court y, box x1, y1, x2, y2] */
const PathSchema = z.array(z.tuple([z.number(), z.number(), z.number(), z.number(), z.number(), z.number(), z.number()]))

const PlayerSchema = z.object({
  playerId: z.string(),
  position: z.number().int(),
  source: z.enum(['number', 'rotation', 'entered', 'expected']),
  clear: z.boolean(),
  /** Where the player stood at the serve. Null if the film did not show it and nobody entered it. */
  at: PointSchema.nullable(),
  /** The usual place for this court position. Nothing measured it. */
  usual: PointSchema,
  seenAtServe: z.boolean(),
  anchor: AnchorSchema.nullable(),
  entryIds: z.array(z.string()),
  path: PathSchema.optional(),
})

const OtherSchema = z.object({
  trackId: z.number().int(),
  anchor: AnchorSchema,
  notPlayer: z.boolean(),
  entryIds: z.array(z.string()),
  path: PathSchema.optional(),
})

export const RallyPositionsSchema = z.object({
  rallyId: z.string(),
  number: z.number().int(),
  start: z.number(),
  end: z.number(),
  serve: z.number(),
  team: z.enum(['home', 'away']),
  serving: z.boolean(),
  status: z.enum(['ready', 'outOfDate', 'missing', 'skipped']),
  reason: z.string().nullable(),
  players: z.array(PlayerSchema),
  others: z.array(OtherSchema),
})

const PositionsSchema = z.object({ rallies: z.array(RallyPositionsSchema) })

export type RallyPositions = z.infer<typeof RallyPositionsSchema>
export type TrackedPlayer = RallyPositions['players'][number]
export type TrackedOther = RallyPositions['others'][number]
export type Path = z.infer<typeof PathSchema>

export type Entry = { setId: string; rallyId: string; x: number; y: number } & (
  | { kind: 'name'; time: number; playerId: string | null }
  | { kind: 'spot'; playerId: string }
)

export type PositionsJob = {
  id: string
  kind: string
  status: 'queued' | 'running' | 'done' | 'failed' | 'cancelled'
  progress: number
  error: string | null
  cancelRequested: boolean
  request: { setId?: string }
}

export async function getPositions(setId: string): Promise<RallyPositions[]> {
  return PositionsSchema.parse(await request(`/api/positions?setId=${encodeURIComponent(setId)}`)).rallies
}

export async function getRallyPositions(setId: string, rallyId: string): Promise<RallyPositions> {
  const query = new URLSearchParams({ setId, rallyId })
  return RallyPositionsSchema.parse(await request(`/api/positions/rally?${query.toString()}`))
}

/** The newest positions job of a set. */
export async function getPositionsJob(setId: string): Promise<PositionsJob | null> {
  const body = (await request('/api/jobs')) as { jobs: PositionsJob[] }
  return body.jobs.find((job) => job.kind === 'positions' && job.request.setId === setId) ?? null
}

export async function startPositionsJob(setId: string): Promise<void> {
  await request('/api/jobs', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ kind: 'positions', setId }),
  })
}

export async function saveEntry(entry: Entry): Promise<void> {
  await request('/api/positions/entries', {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(entry),
  })
}

export async function removeEntry(id: string): Promise<void> {
  await request(`/api/positions/entries/${encodeURIComponent(id)}`, { method: 'DELETE' })
}
