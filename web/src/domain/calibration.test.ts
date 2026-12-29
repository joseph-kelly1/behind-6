import { describe, expect, it } from 'vitest'
import { exportProjectJson, restoreProjectJson } from '../persist.ts'
import { cloneSample } from '../sample.ts'
import type { MatchSet, Point } from '../schema.ts'
import { ProjectSchema } from '../schema.ts'
import {
  activeCalibration,
  confirmEarlierFilm,
  cornersProblem,
  courtClickPatch,
  courtPoint,
  imagePoint,
  INTERSECTIONS,
  keep,
  needsReview,
  recompute,
  saveCalibration,
  unknownPatch,
  videoClickPatch,
  videoPixel,
  type Pixel,
} from './calibration.ts'
import { APP_CORNERS, rotatePoint, toDisplayPoint } from './court.ts'
import { relinkVideo, updateContact } from './project.ts'

const size = { width: 960, height: 540 }
const sample: Pixel[] = [[50, 475], [910, 475], [700, 130], [260, 130]]
// The camera at the other end, a little off centre.
const otherEnd: Pixel[] = [[120, 500], [880, 450], [690, 150], [300, 170]]

function expectPoint(actual: Point | null, expected: Point) {
  expect(actual?.x).toBeCloseTo(expected.x, 6)
  expect(actual?.y).toBeCloseTo(expected.y, 6)
}

function firstSet(): MatchSet {
  return saveCalibration(cloneSample().sets[0]!, { start: 0, corners: sample, size })
}

function place(set: MatchSet, index: number, time: number, pixel: Pixel = [480, 300]): MatchSet {
  const rally = set.rallies[0]!
  const patch = videoClickPatch({ endpoint: 'origin', pointType: 'floor', pixel, time, calibration: activeCalibration(set, time)! })
  return updateContact(set, rally.id, rally.contacts[index]!.id, patch!)
}

describe('mapping', () => {
  it.each([sample, otherEnd])('round trips corners and named intersections (%#)', (...corners) => {
    const quad = corners as Pixel[]
    APP_CORNERS.forEach(([x, y], index) => {
      expectPoint(courtPoint(quad, quad[index]!), { x, y })
      expect(imagePoint(quad, { x, y })[0]).toBeCloseTo(quad[index]![0], 6)
    })
    for (const { court } of INTERSECTIONS) {
      expectPoint(courtPoint(quad, imagePoint(quad, court)), court)
    }
  })

  it('keeps an off court serve outside the lines and refuses a pixel above the horizon', () => {
    const behind = imagePoint(sample, { x: 4, y: -1.2 })
    expectPoint(courtPoint(sample, behind), { x: 4, y: -1.2 })
    expect(courtPoint(sample, [480, -900])).toBeNull()
  })

  it('recovers the original coordinates after two orientation switches', () => {
    const point = courtPoint(sample, [300, 300])!
    expectPoint(rotatePoint(rotatePoint(point)), point)
    expectPoint(toDisplayPoint(toDisplayPoint(point, 'away', 'team'), 'away', 'team'), point)
  })

  it('converts letterboxed and pillarboxed clicks to film pixels', () => {
    const rect = { left: 10, top: 20, width: 480, height: 400 }
    // 960x540 in 480x400 is drawn at 480x270 with 65 px bars above and below.
    expect(videoPixel({ clientX: 10, clientY: 85 }, rect, size)).toEqual([0, 0])
    expect(videoPixel({ clientX: 250, clientY: 220 }, rect, size)).toEqual([480, 270])
    expect(videoPixel({ clientX: 250, clientY: 40 }, rect, size)).toBeNull()
    const wide = { left: 0, top: 0, width: 1200, height: 540 }
    expect(videoPixel({ clientX: 120, clientY: 0 }, wide, size)).toEqual([0, 0])
    expect(videoPixel({ clientX: 60, clientY: 0 }, wide, size)).toBeNull()
  })

  it('rejects repeated, collinear and crossed corners', () => {
    expect(cornersProblem(sample)).toBeNull()
    expect(cornersProblem([sample[0]!, sample[0]!, sample[2]!, sample[3]!])).toMatch(/different/)
    expect(cornersProblem([[0, 0], [5, 5], [10, 10], [0, 10]])).toMatch(/line/)
    expect(cornersProblem([sample[0]!, sample[2]!, sample[1]!, sample[3]!])).toMatch(/order/)
  })
})

describe('saved calibrations', () => {
  it('uses the calibration active at the film time after a camera move', () => {
    const set = saveCalibration(firstSet(), { start: 30, corners: otherEnd, size })
    expect(activeCalibration(set, 29.9)?.corners).toEqual(sample)
    expect(activeCalibration(set, 30)?.corners).toEqual(otherEnd)
  })

  it('records where a click came from and marks an airborne hit as an estimate', () => {
    const set = firstSet()
    const calibration = set.calibrations![0]!
    const patch = videoClickPatch({ endpoint: 'origin', pointType: 'takeoff', pixel: [480, 300], time: 3, calibration })
    expect(patch?.origin).toMatchObject({ estimated: true })
    expect(patch?.originSource).toMatchObject({ pixel: [480, 300], time: 3, from: 'videoClick', calibrationId: calibration.id, calibrationVersion: 1 })
    const ball = videoClickPatch({ endpoint: 'origin', pointType: 'ball', pixel: [480, 90], time: 3, calibration })
    expect(ball).toEqual({ ballSource: expect.objectContaining({ pixel: [480, 90], pointType: 'ball' }) })
    const court = courtClickPatch(set.rallies[0]!.contacts[0]!, 'end', { x: 1, y: 2 })
    expect(court.endSource).toMatchObject({ from: 'courtClick', pixel: null, calibrationId: null })
    expect(unknownPatch('end')).toEqual({ end: null, endSource: null })
  })

  it('flags only the points an edit affects and never moves them on its own', () => {
    let set = saveCalibration(firstSet(), { start: 30, corners: otherEnd, size })
    set = place(place(set, 0, 5), 1, 40)
    const before = set.rallies[0]!.contacts.map((contact) => contact.origin)
    const first = set.calibrations![0]!
    const shifted = sample.map(([x, y]) => [x + 12, y] as Pixel)
    const edited = saveCalibration(set, { id: first.id, start: 0, corners: shifted, size })
    expect(edited.calibrations![0]!.version).toBe(2)
    expect(edited.rallies[0]!.contacts.map((contact) => contact.origin)).toEqual(before)
    const stale = needsReview(edited)
    expect(stale.map((item) => item.contact.id)).toEqual([set.rallies[0]!.contacts[0]!.id])

    const kept = keep(edited, stale[0]!)
    expect(needsReview(kept)).toHaveLength(0)
    expect(kept.rallies[0]!.contacts[0]!.originSource).toMatchObject({ review: 'kept', calibrationVersion: 1 })

    const redone = recompute(edited, stale[0]!)!
    expect(needsReview(redone)).toHaveLength(0)
    expectPoint(redone.rallies[0]!.contacts[0]!.origin, courtPoint(shifted, [480, 300])!)
    expect(redone.rallies[0]!.confirmed).toBe(set.rallies[0]!.confirmed)
  })

  it('flags points that fall after a newly added camera move', () => {
    const set = place(place(firstSet(), 0, 2.2), 1, 4)
    const moved = saveCalibration(set, { start: 3, corners: otherEnd, size })
    expect(needsReview(moved).map((item) => item.source.time)).toEqual([4])
  })

  it('measures check points and survives JSON export and restore', () => {
    const set = firstSet()
    const id = set.calibrations![0]!.id
    expect(set.calibrations![0]!.error).toBeNull()
    const exact = imagePoint(sample, { x: 0, y: 9 })
    const checked = saveCalibration(set, {
      id,
      start: 0,
      corners: sample,
      size,
      checks: [{ pixel: [exact[0] + 6, exact[1]], court: { x: 0, y: 9 } }],
    })
    expect(checked.calibrations![0]!.error?.pixels).toBeCloseTo(6, 6)
    expect(checked.calibrations![0]!.error?.metres).toBeGreaterThan(0.05)
    expect(checked.calibrations![0]!.version).toBe(1)

    const project = cloneSample()
    project.sets[0] = place(checked, 0, 2.2)
    const restored = restoreProjectJson(exportProjectJson(project))
    expect(restored.sets[0]!.calibrations).toEqual(project.sets[0]!.calibrations)
    expect(restored.sets[0]!.rallies[0]!.contacts[0]!.originSource).toEqual(project.sets[0]!.rallies[0]!.contacts[0]!.originSource)

    project.sets[0]!.calibrations![0]!.corners = [[0, 0], [1, 1], [2, 2], [3, 0]]
    expect(ProjectSchema.safeParse(project).success).toBe(false)
  })
})

describe('relinking a set to other film', () => {
  const placed = () => place(firstSet(), 0, 2)

  it('keeps the calibrations but does not use them for the new film', () => {
    const relinked = relinkVideo(placed(), 'other-film', 60, 30)
    expect(relinked.calibrations).toHaveLength(1)
    expect(activeCalibration(relinked, 2)).toBeNull()
    expect(relinked.rallies[0]!.contacts[0]!.originSource?.review).toBe('needsReview')
    expect(ProjectSchema.shape.sets.element.safeParse(relinked).success).toBe(true)
  })

  it('confirms them in one step on the same film', () => {
    const back = confirmEarlierFilm(relinkVideo(placed(), 'same-film-again', placed().duration, 30), size)
    expect(activeCalibration(back, 2)?.version).toBe(1)
    expect(back.rallies[0]!.contacts[0]!.originSource?.review).toBe('placed')
  })

  it('leaves one unconfirmed when the picture size or length does not fit', () => {
    const late = saveCalibration(firstSet(), { start: 50, corners: otherEnd, size })
    const short = confirmEarlierFilm(relinkVideo(late, 'short', 20, 30), size)
    expect(activeCalibration(short, 55)?.start).toBe(0)
    expect(short.calibrations?.map((item) => item.earlierFilm ?? false)).toEqual([false, true])
    const small = confirmEarlierFilm(relinkVideo(late, 'small', 60, 30), { width: 640, height: 360 })
    expect(activeCalibration(small, 55)).toBeNull()
  })

  it('does not mark anything when the film stays the same', () => {
    const set = { ...placed(), videoId: 'film-a' }
    expect(activeCalibration(relinkVideo(set, 'film-a', 60, 30), 2)).not.toBeNull()
  })
})

describe('the source of a linked end', () => {
  it('names the click that produced the copied point, also after unlinking', () => {
    let set = firstSet()
    const rally = set.rallies[0]!
    const [from, to] = [rally.contacts[0]!, rally.contacts[1]!]
    const click = (contactId: string, endpoint: 'origin' | 'end', time: number, pixel: Pixel) => {
      const patch = videoClickPatch({ endpoint, pointType: 'floor', pixel, time, calibration: activeCalibration(set, time)! })
      set = updateContact(set, rally.id, contactId, patch!)
    }
    set = updateContact(set, rally.id, from.id, { nextId: null })
    click(from.id, 'end', 2, [480, 300])
    click(to.id, 'origin', 3, [600, 400])
    set = updateContact(set, rally.id, from.id, { nextId: to.id })
    set = updateContact(set, rally.id, from.id, { nextId: null })
    const after = set.rallies[0]!.contacts.find((item) => item.id === from.id)!
    const next = set.rallies[0]!.contacts.find((item) => item.id === to.id)!
    expect(after.end).toEqual(next.origin)
    expect(after.endSource).toEqual(next.originSource)
  })

  it('records no source when the copied point has none', () => {
    let set = firstSet()
    const rally = set.rallies[0]!
    const [from, to] = [rally.contacts[0]!, rally.contacts[1]!]
    set = updateContact(set, rally.id, from.id, { nextId: null })
    const patch = videoClickPatch({ endpoint: 'end', pointType: 'floor', pixel: [480, 300], time: 2, calibration: activeCalibration(set, 2)! })
    set = updateContact(set, rally.id, from.id, patch!)
    set = updateContact(set, rally.id, to.id, { origin: { x: 1, y: 2 }, originSource: undefined })
    set = updateContact(set, rally.id, from.id, { nextId: to.id })
    expect(set.rallies[0]!.contacts.find((item) => item.id === from.id)!.endSource).toBeNull()
  })
})
