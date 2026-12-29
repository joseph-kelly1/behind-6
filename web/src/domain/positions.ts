import type { Path, RallyPositions, TrackedPlayer } from '../positions.ts'
import type { Point } from '../schema.ts'

/** A sample this close to the film time counts as the person being seen now. */
const NOW = 0.35

export const SOURCE_LABELS: Record<TrackedPlayer['source'], string> = {
  number: 'Read the number',
  rotation: 'From the rotation and clothes',
  entered: 'Entered by you',
  expected: 'Not seen',
}

export const STATUS_LABELS: Record<RallyPositions['status'], string> = {
  ready: 'ready',
  outOfDate: 'out of date',
  missing: 'not tracked yet',
  skipped: 'skipped',
}

/** The part of the court the diagram shows, in court metres. It holds the near half and room around it. */
export const DIAGRAM = { left: -3, right: 12, bottom: -5, top: 10 }
const WIDE = DIAGRAM.right - DIAGRAM.left
const TALL = DIAGRAM.top - DIAGRAM.bottom

export const DIAGRAM_BOX = `0 0 ${WIDE} ${TALL}`

const within = (value: number, low: number, high: number) => Math.min(high, Math.max(low, value))

/** Court metres to diagram units. The net is at the top. A point outside the diagram stays on its edge. */
export function toDiagram({ x, y }: Point): Point {
  return { x: within(x, DIAGRAM.left, DIAGRAM.right) - DIAGRAM.left, y: DIAGRAM.top - within(y, DIAGRAM.bottom, DIAGRAM.top) }
}

/** A click on the diagram to court metres. */
export function fromDiagramClick(
  client: { clientX: number; clientY: number },
  rect: { left: number; top: number; width: number; height: number },
): Point | null {
  if (!(rect.width > 0 && rect.height > 0)) return null
  const round = (value: number) => Math.round(value * 100) / 100
  return {
    x: round(within(DIAGRAM.left + ((client.clientX - rect.left) / rect.width) * WIDE, DIAGRAM.left, DIAGRAM.right)),
    y: round(within(DIAGRAM.top - ((client.clientY - rect.top) / rect.height) * TALL, DIAGRAM.bottom, DIAGRAM.top)),
  }
}

export function sampleAt(path: Path, time: number): Path[number] | null {
  let best: Path[number] | null = null
  for (const sample of path) {
    if (Math.abs(sample[0] - time) <= NOW && (!best || Math.abs(sample[0] - time) < Math.abs(best[0] - time))) best = sample
  }
  return best
}

export type Dot = Point & { kind: 'seen' | 'last' | 'entered' | 'usual' }

/** Where to draw a player at a film time, and how sure the diagram may look about it. */
export function dotAt(player: TrackedPlayer, time: number): Dot {
  const path = player.path ?? []
  const now = sampleAt(path, time)
  if (now) return { x: now[1], y: now[2], kind: 'seen' }
  const earlier = path.filter((sample) => sample[0] < time).at(-1)
  if (earlier) return { x: earlier[1], y: earlier[2], kind: 'last' }
  if (player.at) return { ...player.at, kind: player.seenAtServe ? 'seen' : 'entered' }
  return { ...player.usual, kind: 'usual' }
}

export const DOT_NOTES: Record<Dot['kind'], string> = {
  seen: '',
  last: 'last seen here',
  entered: 'entered by you',
  usual: 'not seen, usual place',
}

/** The first name, for drawings with little room. The full name when two players share it. */
export function shortName(playerId: string, players: Array<{ id: string; name: string }>, fallback: string): string {
  const first = (name: string) => name.trim().split(/\s+/)[0] ?? ''
  const own = players.find((player) => player.id === playerId)
  if (!own || !first(own.name)) return fallback
  return players.filter((player) => first(player.name) === first(own.name)).length > 1 ? own.name : first(own.name)
}

export function needsCheck(player: TrackedPlayer): boolean {
  return !player.clear && player.source !== 'expected'
}

export function countSummary(rallies: RallyPositions[]): string {
  const count = (status: RallyPositions['status']) => rallies.filter((rally) => rally.status === status).length
  return `${count('ready')} ready, ${count('outOfDate')} out of date, ${count('missing')} not tracked yet, ${count('skipped')} skipped.`
}

export function clock(seconds: number): string {
  const whole = Math.floor(seconds)
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, '0')}`
}
