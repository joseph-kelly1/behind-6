import { newId } from '../ids.ts'
import type { Calibration, Contact, MatchSet, Point, PointSource, Skill } from '../schema.ts'
import { APP_CORNERS, applyHomography, homography } from './court.ts'
import { updateContact } from './project.ts'

export type Pixel = [number, number]
export type Endpoint = 'origin' | 'end'
export type PointType = PointSource['pointType']
export type Size = { width: number; height: number }

export const CORNER_NAMES = ['near left', 'near right', 'far right', 'far left']

export const COURT_LINES: Array<{ name: string; from: Point; to: Point }> = [
  { name: 'left sideline', from: { x: 0, y: 0 }, to: { x: 0, y: 18 } },
  { name: 'right sideline', from: { x: 9, y: 0 }, to: { x: 9, y: 18 } },
  { name: 'near end line', from: { x: 0, y: 0 }, to: { x: 9, y: 0 } },
  { name: 'near attack line', from: { x: 0, y: 6 }, to: { x: 9, y: 6 } },
  { name: 'net line', from: { x: 0, y: 9 }, to: { x: 9, y: 9 } },
  { name: 'far attack line', from: { x: 0, y: 12 }, to: { x: 9, y: 12 } },
  { name: 'far end line', from: { x: 0, y: 18 }, to: { x: 9, y: 18 } },
]

/** Line intersections that are not one of the four marked corners. */
export const INTERSECTIONS: Array<{ name: string; court: Point }> = [
  ['Near attack line', 6],
  ['Net line', 9],
  ['Far attack line', 12],
].flatMap(([line, y]) => [
  { name: `${line} at left sideline`, court: { x: 0, y: y as number } },
  { name: `${line} at right sideline`, court: { x: 9, y: y as number } },
])

/** Maps a pointer position to film pixels. The video is drawn with object-fit: contain. */
export function videoPixel(
  client: { clientX: number; clientY: number },
  rect: { left: number; top: number; width: number; height: number },
  video: Size,
): Pixel | null {
  if (!(video.width > 0 && video.height > 0 && rect.width > 0 && rect.height > 0)) return null
  const scale = Math.min(rect.width / video.width, rect.height / video.height)
  const x = (client.clientX - rect.left - (rect.width - video.width * scale) / 2) / scale
  const y = (client.clientY - rect.top - (rect.height - video.height * scale) / 2) / scale
  if (x < 0 || y < 0 || x > video.width || y > video.height) return null
  return [x, y]
}

/** The same rule as server/calibration.py. */
export function cornersProblem(corners: Array<[number, number]>): string | null {
  if (corners.length !== 4 || corners.some((corner) => !corner.every(Number.isFinite))) {
    return 'Calibration needs four corners'
  }
  const turns: number[] = []
  for (const [a, b, c] of [[0, 1, 2], [1, 2, 3], [2, 3, 0], [3, 0, 1]] as const) {
    const [p, q, r] = [corners[a]!, corners[b]!, corners[c]!]
    const first = [q[0] - p[0], q[1] - p[1]] as const
    const second = [r[0] - q[0], r[1] - q[1]] as const
    const lengths = Math.hypot(...first) * Math.hypot(...second)
    const cross = first[0] * second[1] - first[1] * second[0]
    if (lengths === 0 || Math.abs(cross) <= 1e-3 * lengths) {
      return 'The four corners must be different points, with no three in a line'
    }
    turns.push(Math.sign(cross))
  }
  if (turns.some((turn) => turn !== turns[0])) {
    return 'Mark the corners in order: near left, near right, far right, far left'
  }
  return null
}

/** Floor position in court metres, or null for a pixel at or above the floor's horizon. */
export function courtPoint(corners: Array<[number, number]>, pixel: Pixel): Point | null {
  if (cornersProblem(corners)) return null
  const matrix = homography(corners, APP_CORNERS)
  const depth = ([x, y]: Pixel) => matrix[2][0] * x + matrix[2][1] * y + matrix[2][2]
  const middle: Pixel = [
    corners.reduce((sum, corner) => sum + corner[0], 0) / 4,
    corners.reduce((sum, corner) => sum + corner[1], 0) / 4,
  ]
  if (depth(pixel) * depth(middle) <= 1e-12) return null
  return applyHomography(matrix, pixel)
}

export function imagePoint(corners: Array<[number, number]>, court: Point): Pixel {
  const mapped = applyHomography(homography(APP_CORNERS, corners), [court.x, court.y])
  return [mapped.x, mapped.y]
}

export function checkError(corners: Array<[number, number]>, check: { pixel: Pixel; court: Point }) {
  const expected = imagePoint(corners, check.court)
  const mapped = courtPoint(corners, check.pixel)
  return {
    pixels: Math.hypot(check.pixel[0] - expected[0], check.pixel[1] - expected[1]),
    metres: mapped ? Math.hypot(mapped.x - check.court.x, mapped.y - check.court.y) : null,
  }
}

/** Average over the check points. Null without check points: there is nothing measured. */
export function alignmentError(calibration: Pick<Calibration, 'corners' | 'checks'>): Calibration['error'] {
  const errors = (calibration.checks ?? []).map((check) => checkError(calibration.corners, check))
  const measured = errors.filter((item): item is { pixels: number; metres: number } => item.metres !== null)
  if (measured.length === 0) return null
  return {
    pixels: measured.reduce((sum, item) => sum + item.pixels, 0) / measured.length,
    metres: measured.reduce((sum, item) => sum + item.metres, 0) / measured.length,
  }
}

export function activeCalibration(set: MatchSet, time: number): Calibration | null {
  let active: Calibration | null = null
  for (const item of set.calibrations ?? []) {
    if (!item.earlierFilm && item.start <= time + 1e-6 && (!active || item.start >= active.start)) active = item
  }
  return active
}

/**
 * Sets each saved video point's review status from the map that now covers its film time.
 * It never changes a coordinate.
 */
export function syncReview(set: MatchSet): MatchSet {
  const review = (source: PointSource | null | undefined): PointSource | null | undefined => {
    if (!source || source.from !== 'videoClick' || source.pointType === 'ball') return source
    const current = activeCalibration(set, source.time)
    const same = (id: string | null | undefined, version: number | null | undefined) =>
      current !== null && current.id === id && current.version === version
    const next = same(source.calibrationId, source.calibrationVersion)
      ? 'placed'
      : same(source.keptFor?.id, source.keptFor?.version)
        ? 'kept'
        : 'needsReview'
    return next === source.review ? source : { ...source, review: next }
  }
  return {
    ...set,
    rallies: set.rallies.map((rally) => ({
      ...rally,
      contacts: rally.contacts.map((contact) => {
        const originSource = review(contact.originSource)
        const endSource = review(contact.endSource)
        return originSource === contact.originSource && endSource === contact.endSource
          ? contact
          : { ...contact, originSource, endSource }
      }),
    })),
  }
}

/** Adds or replaces one calibration. A change of corners or film size raises the version. */
export function saveCalibration(
  set: MatchSet,
  input: { id?: string; start: number; corners: Array<[number, number]>; size: Size; checks?: Calibration['checks'] },
): MatchSet {
  const problem = cornersProblem(input.corners)
  if (problem) throw new Error(problem)
  const previous = (set.calibrations ?? []).find((item) => item.id === input.id)
  const moved =
    previous &&
    (JSON.stringify(previous.corners) !== JSON.stringify(input.corners) ||
      previous.width !== input.size.width ||
      previous.height !== input.size.height)
  const sameFilm = previous && previous.width === input.size.width && previous.height === input.size.height
  const checks = input.checks ?? (sameFilm ? previous.checks : []) ?? []
  const next: Calibration = {
    ...previous,
    id: previous?.id ?? newId(),
    start: input.start,
    corners: input.corners,
    width: input.size.width,
    height: input.size.height,
    version: previous ? previous.version + (moved ? 1 : 0) : 1,
    checks,
    error: alignmentError({ corners: input.corners, checks }),
  }
  const others = (set.calibrations ?? []).filter((item) => item.id !== next.id)
  return syncReview({ ...set, calibrations: [...others, next].sort((a, b) => a.start - b.start) })
}

export function removeCalibration(set: MatchSet, id: string): MatchSet {
  return syncReview({ ...set, calibrations: (set.calibrations ?? []).filter((item) => item.id !== id) })
}

/** Keeps the maps after a relink, but stops using them until a reviewer confirms or removes them. */
export function markEarlierFilm(set: MatchSet): MatchSet {
  if (!set.calibrations?.length) return set
  return syncReview({ ...set, calibrations: set.calibrations.map((item) => ({ ...item, earlierFilm: true })) })
}

/**
 * Puts the earlier maps back into use. One stays unconfirmed if the picture size differs, if it starts
 * after the film ends, or if a map made for this film already starts at the same time.
 */
export function confirmEarlierFilm(set: MatchSet, size: Size): MatchSet {
  const all = set.calibrations ?? []
  const calibrations = all.map((item) =>
    item.earlierFilm &&
    item.width === size.width &&
    item.height === size.height &&
    (set.duration <= 0 || item.start <= set.duration) &&
    !all.some((other) => !other.earlierFilm && Math.abs(other.start - item.start) < 0.001)
      ? { ...item, earlierFilm: false }
      : item,
  )
  return syncReview({ ...set, calibrations })
}

/** The point types a reviewer may choose. The first is the default. */
export function pointTypes(skill: Skill, endpoint: Endpoint): PointType[] {
  if (endpoint === 'end') return ['floor', 'ball']
  if (skill === 'attack' || skill === 'block') return ['takeoff', 'ball']
  if (skill === 'serve') return ['takeoff', 'floor', 'ball']
  return ['floor', 'takeoff', 'ball']
}

/** An end that the next contact supplies cannot be placed or cleared on this contact. */
export function endFollowsNext(contact: Contact, contacts: Contact[]): boolean {
  return Boolean(contact.nextId && contacts.find((item) => item.id === contact.nextId)?.origin)
}

function floorPatch(endpoint: Endpoint, point: Point, source: PointSource): Partial<Contact> {
  const stored = { ...point, estimated: source.pointType === 'takeoff' }
  return endpoint === 'origin' ? { origin: stored, originSource: source } : { end: stored, endSource: source }
}

/** A ball pixel is kept on its own. It is off the floor, so it is never mapped. */
export function videoClickPatch(input: {
  endpoint: Endpoint
  pointType: PointType
  pixel: Pixel
  time: number
  calibration: Calibration
}): Partial<Contact> | null {
  const { endpoint, pointType, pixel, time, calibration } = input
  const source: PointSource = {
    pixel,
    time,
    pointType,
    from: 'videoClick',
    calibrationId: calibration.id,
    calibrationVersion: calibration.version,
    review: 'placed',
  }
  if (pointType === 'ball') return { ballSource: source }
  const point = courtPoint(calibration.corners, pixel)
  return point ? floorPatch(endpoint, point, source) : null
}

export function courtClickPatch(contact: Contact, endpoint: Endpoint, point: Point): Partial<Contact> {
  return floorPatch(endpoint, point, {
    pixel: null,
    time: contact.time,
    pointType: pointTypes(contact.skill, endpoint)[0]!,
    from: 'courtClick',
    calibrationId: null,
    calibrationVersion: null,
    review: 'placed',
  })
}

export function unknownPatch(endpoint: Endpoint): Partial<Contact> {
  return endpoint === 'origin' ? { origin: null, originSource: null } : { end: null, endSource: null }
}

export type ReviewItem = { rallyId: string; contact: Contact; endpoint: Endpoint; source: PointSource }

export function needsReview(set: MatchSet): ReviewItem[] {
  return set.rallies.flatMap((rally) =>
    rally.contacts.flatMap((contact) =>
      (['origin', 'end'] as const).flatMap((endpoint) => {
        const source = endpoint === 'origin' ? contact.originSource : contact.endSource
        if (source?.review !== 'needsReview' || !contact[endpoint]) return []
        if (endpoint === 'end' && endFollowsNext(contact, rally.contacts)) return []
        return [{ rallyId: rally.id, contact, endpoint, source }]
      }),
    ),
  )
}

/** Maps the saved pixel again with the calibration that now covers its film time. */
export function recompute(set: MatchSet, item: ReviewItem): MatchSet | null {
  const calibration = activeCalibration(set, item.source.time)
  if (!calibration || !item.source.pixel) return null
  const patch = videoClickPatch({
    endpoint: item.endpoint,
    pointType: item.source.pointType,
    pixel: item.source.pixel,
    time: item.source.time,
    calibration,
  })
  return patch ? updateContact(set, item.rallyId, item.contact.id, patch) : null
}

/** Accepts the saved coordinate. The record still names the calibration that produced it. */
export function keep(set: MatchSet, item: ReviewItem): MatchSet {
  const current = activeCalibration(set, item.source.time)
  const source: PointSource = {
    ...item.source,
    review: 'kept',
    keptFor: current ? { id: current.id, version: current.version } : null,
  }
  return updateContact(
    set,
    item.rallyId,
    item.contact.id,
    item.endpoint === 'origin' ? { originSource: source } : { endSource: source },
  )
}
