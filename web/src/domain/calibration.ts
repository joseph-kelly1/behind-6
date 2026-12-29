import { newId } from '../ids.ts'
import type { Calibration, Contact, MatchSet, Point, PointSource, Skill } from '../schema.ts'
import { APP_CORNERS, COURT_WIDTH, applyHomography, homography } from './court.ts'
import { updateContact } from './project.ts'

export type Pixel = [number, number]
export type Endpoint = 'origin' | 'end'
export type PointType = PointSource['pointType']
export type Size = { width: number; height: number }
export type ReferencePoint = { pixel: Pixel; court: Point }
/** A saved camera map. It holds `corners` or `points`, never both. Bare corners are accepted too. */
export type CameraMap = Pixel[] | { corners?: Pixel[] | null; points?: ReferencePoint[] | null }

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

/** The lines across the court that a reviewer may click. */
export const CROSS_LINES = COURT_LINES.slice(2).map((line) => ({ name: line.name, y: line.from.y }))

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

/** The same rule as server/calibration.py. */
export function mapProblem(map: CameraMap): string | null {
  if (Array.isArray(map)) return cornersProblem(map)
  const { corners, points } = map
  if ((corners == null) === (points == null)) return 'Calibration needs corners or reference points, not both'
  if (corners != null) return cornersProblem(corners)
  const [first, second, third, fourth] = points!
  const near = first?.court.y
  const far = third?.court.y
  const rectangle =
    points!.length === 4 &&
    CROSS_LINES.some((line) => line.y === near) &&
    CROSS_LINES.some((line) => line.y === far) &&
    near! < far! &&
    [[0, near], [COURT_WIDTH, near], [COURT_WIDTH, far], [0, far]].every(
      ([x, y], index) => [first, second, third, fourth][index]!.court.x === x && [first, second, third, fourth][index]!.court.y === y,
    )
  if (!rectangle) return 'Calibration reference points must be where two sidelines cross two court lines'
  return cornersProblem(points!.map((point) => point.pixel))
}

/** The four pixels of a map and the court position of each. */
function references(map: CameraMap): { pixels: Pixel[]; court: Pixel[] } {
  if (Array.isArray(map)) return { pixels: map, court: APP_CORNERS }
  if (map.points) {
    return { pixels: map.points.map((p) => p.pixel), court: map.points.map((p) => [p.court.x, p.court.y]) }
  }
  return { pixels: map.corners ?? [], court: APP_CORNERS }
}

const middle = (points: Pixel[]): Pixel => [
  points.reduce((sum, point) => sum + point[0], 0) / points.length,
  points.reduce((sum, point) => sum + point[1], 0) / points.length,
]

/** The court to film matrix, and the depth of a court position. Depth is 1 among the reference points and 0 or less behind the camera. */
function projection(from: Pixel[], to: Pixel[]) {
  const matrix = homography(from, to)
  const w = ([x, y]: Pixel) => matrix[2][0] * x + matrix[2][1] * y + matrix[2][2]
  const reference = w(middle(from))
  return { matrix, depth: (point: Pixel) => w(point) / reference }
}

/** Floor position in court metres, or null for a pixel at or above the floor's horizon. */
export function courtPoint(map: CameraMap, pixel: Pixel): Point | null {
  if (mapProblem(map)) return null
  const { pixels, court } = references(map)
  const { matrix, depth } = projection(pixels, court)
  if (depth(pixel) <= 1e-9) return null
  return applyHomography(matrix, pixel)
}

export function imagePoint(map: CameraMap, court: Point): Pixel {
  const known = references(map)
  const mapped = applyHomography(homography(known.court, known.pixels), [court.x, court.y])
  return [mapped.x, mapped.y]
}

/** A court line on the film, cut off where it goes behind the camera. Null if all of it is behind. */
export function imageLine(map: CameraMap, from: Point, to: Point): [Pixel, Pixel] | null {
  const known = references(map)
  const { matrix, depth } = projection(known.court, known.pixels)
  const ends: Pixel[] = [[from.x, from.y], [to.x, to.y]]
  const depths = ends.map(depth)
  const limit = 0.02
  if (depths.every((value) => value < limit)) return null
  return ends.map((end, index) => {
    const own = depths[index]!
    const other = depths[1 - index]!
    const share = own < limit ? (limit - own) / (other - own) : 0
    const mapped = applyHomography(matrix, [
      end[0] + (ends[1 - index]![0] - end[0]) * share,
      end[1] + (ends[1 - index]![1] - end[1]) * share,
    ])
    return [mapped.x, mapped.y]
  }) as [Pixel, Pixel]
}

export function checkError(map: CameraMap, check: { pixel: Pixel; court: Point }) {
  const expected = imagePoint(map, check.court)
  const mapped = courtPoint(map, check.pixel)
  return {
    pixels: Math.hypot(check.pixel[0] - expected[0], check.pixel[1] - expected[1]),
    metres: mapped ? Math.hypot(mapped.x - check.court.x, mapped.y - check.court.y) : null,
  }
}

export type LinePicks = [Pixel, Pixel]

/** Where the line through one pair of clicks meets the line through another. Null if they are parallel. */
function intersect([a, b]: LinePicks, [c, d]: LinePicks): Pixel | null {
  const first = [b[0] - a[0], b[1] - a[1]] as const
  const second = [d[0] - c[0], d[1] - c[1]] as const
  const cross = first[0] * second[1] - first[1] * second[0]
  if (Math.abs(cross) <= 0.02 * Math.hypot(...first) * Math.hypot(...second)) return null
  const share = ((c[0] - a[0]) * second[1] - (c[1] - a[1]) * second[0]) / cross
  return [a[0] + first[0] * share, a[1] + first[1] * share]
}

/**
 * Builds a camera map from two clicks on each sideline and on two cross lines. It gives the four
 * full court corners when they can be stored. It gives the four line intersections when a corner is
 * behind the camera or very far outside the picture. Throws a message the user can act on.
 */
export function mapFromLines(input: {
  left: LinePicks
  right: LinePicks
  cross: Array<{ y: number; picks: LinePicks }>
  size: Size
}): { corners: Pixel[] } | { points: ReferencePoint[] } {
  const [near, far] = [...input.cross].sort((a, b) => a.y - b.y)
  if (!near || !far || near.y === far.y) throw new Error('Choose two different court lines')
  const name = (y: number) => CROSS_LINES.find((line) => line.y === y)?.name ?? 'court line'
  const picked: Array<[string, LinePicks]> = [
    ['left sideline', input.left],
    ['right sideline', input.right],
    [name(near.y), near.picks],
    [name(far.y), far.picks],
  ]
  for (const [line, [a, b]] of picked) {
    if (Math.hypot(b[0] - a[0], b[1] - a[1]) < 10) {
      throw new Error(`The two clicks on the ${line} are too close. Click two points far apart`)
    }
  }
  const round = (value: number) => Math.round(value * 100) / 100
  const cross = (side: LinePicks, picks: LinePicks): Pixel => {
    const at = intersect(side, picks)
    if (!at) throw new Error('A court line runs parallel to a sideline. Check the clicks on each line')
    return [round(at[0]), round(at[1])]
  }
  const points: ReferencePoint[] = [
    { court: { x: 0, y: near.y }, pixel: cross(input.left, near.picks) },
    { court: { x: COURT_WIDTH, y: near.y }, pixel: cross(input.right, near.picks) },
    { court: { x: COURT_WIDTH, y: far.y }, pixel: cross(input.right, far.picks) },
    { court: { x: 0, y: far.y }, pixel: cross(input.left, far.picks) },
  ]
  const [nearLeft, nearRight, farRight, farLeft] = points.map((point) => point.pixel) as [Pixel, Pixel, Pixel, Pixel]
  if (nearLeft[0] >= nearRight[0] || farLeft[0] >= farRight[0]) {
    throw new Error('The left sideline must be left of the right sideline. Check which line you clicked')
  }
  if (nearLeft[1] + nearRight[1] <= farLeft[1] + farRight[1]) {
    throw new Error(`The ${name(near.y)} must appear below the ${name(far.y)}. Near means nearer to the camera`)
  }
  if (mapProblem({ points })) throw new Error('Those lines do not form a court. Check the clicks on each line')

  const known = references({ points })
  const { depth } = projection(known.court, known.pixels)
  const behind = (corner: Pixel) => depth(corner) <= 0.02
  if (APP_CORNERS.slice(2).some(behind)) {
    throw new Error('Those lines put the far end of the court behind the camera. Check the clicks on each line')
  }
  if (APP_CORNERS.some(behind)) return { points }
  const corners = APP_CORNERS.map(([x, y]): Pixel => {
    const [u, v] = imagePoint({ points }, { x, y })
    return [round(u), round(v)]
  })
  // A corner this far out is nearly behind the camera. Its pixel numbers would lose precision.
  const reach = 10 * Math.max(input.size.width, input.size.height)
  const usable = corners.every((corner) => corner.every((value) => Math.abs(value) <= reach))
  return usable && !cornersProblem(corners) ? { corners } : { points }
}

/** Average over the check points. Null without check points: there is nothing measured. */
export function alignmentError(calibration: Pick<Calibration, 'corners' | 'points' | 'checks'>): Calibration['error'] {
  const errors = (calibration.checks ?? []).map((check) => checkError(calibration, check))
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

/** Adds or replaces one calibration. A change of its map or film size raises the version. */
export function saveCalibration(
  set: MatchSet,
  input: {
    id?: string
    start: number
    corners?: Pixel[] | null
    points?: ReferencePoint[] | null
    size: Size
    checks?: Calibration['checks']
  },
): MatchSet {
  const map = input.points ? { points: input.points, corners: input.corners } : { corners: input.corners }
  const problem = mapProblem(map)
  if (problem) throw new Error(problem)
  const previous = (set.calibrations ?? []).find((item) => item.id === input.id)
  const moved =
    previous &&
    (JSON.stringify([previous.corners, previous.points]) !== JSON.stringify([input.corners, input.points]) ||
      previous.width !== input.size.width ||
      previous.height !== input.size.height)
  const sameFilm = previous && previous.width === input.size.width && previous.height === input.size.height
  const checks = input.checks ?? (sameFilm ? previous.checks : []) ?? []
  const { corners: _corners, points: _points, ...kept } = previous ?? {}
  const next: Calibration = {
    ...kept,
    id: previous?.id ?? newId(),
    start: input.start,
    ...(input.points ? { points: input.points } : { corners: input.corners! }),
    width: input.size.width,
    height: input.size.height,
    version: previous ? previous.version + (moved ? 1 : 0) : 1,
    checks,
    error: alignmentError({ ...map, checks }),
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
  const point = courtPoint(calibration, pixel)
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
