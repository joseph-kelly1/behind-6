import { describe, expect, it } from 'vitest'
import { cloneSample } from '../sample.ts'
import { ProjectSchema } from '../schema.ts'
import {
  courtPoint,
  imageLine,
  imagePoint,
  mapFromLines,
  mapProblem,
  saveCalibration,
  type LinePicks,
  type Pixel,
} from './calibration.ts'

const size = { width: 1920, height: 1080 }

// Real club film with the phone behind the end line. The near corners are off screen.
const first = {
  left: [[0, 790.3], [320, 688.7]] as LinePicks,
  right: [[1486.7, 650], [1920, 785]] as LinePicks,
  cross: [
    { y: 6, picks: [[300, 759], [1700, 759]] as LinePicks },
    { y: 9, picks: [[500, 667], [1400, 667]] as LinePicks },
  ],
  size,
}
// The other end of the same gym.
const second = {
  left: [[0, 830], [445, 672]] as LinePicks,
  right: [[1610, 675], [1920, 770]] as LinePicks,
  cross: [
    { y: 0, picks: [[75, 1070], [1900, 1078]] as LinePicks },
    { y: 6, picks: [[500, 673], [1400, 673]] as LinePicks },
  ],
  size,
}

function expectOn(pixel: Pixel, [a, b]: LinePicks) {
  const distance = Math.abs((b[0] - a[0]) * (pixel[1] - a[1]) - (b[1] - a[1]) * (pixel[0] - a[0])) / Math.hypot(b[0] - a[0], b[1] - a[1])
  expect(distance).toBeLessThan(0.5)
}

describe('calibration from court lines', () => {
  it('keeps reference points when the near end line is behind the camera', () => {
    const map = mapFromLines(first)
    if (!('points' in map)) throw new Error('expected reference points')
    expect(map.points.map((point) => point.court)).toEqual([{ x: 0, y: 6 }, { x: 9, y: 6 }, { x: 9, y: 9 }, { x: 0, y: 9 }])
    expect(map.points[0]!.pixel[0]).toBeCloseTo(98.6, 0)
    expect(map.points[1]!.pixel[0]).toBeCloseTo(1836.6, 0)
    for (const { pixel, court } of map.points) {
      expect(courtPoint(map, pixel)?.x).toBeCloseTo(court.x, 4)
      expect(courtPoint(map, pixel)?.y).toBeCloseTo(court.y, 4)
    }
    // The bottom of the picture is just inside the near end of the court.
    expect(courtPoint(map, [960, 1079])!.y).toBeGreaterThan(0)
    expect(courtPoint(map, [960, 1079])!.y).toBeLessThan(6)
  })

  it('cuts a line off where it goes behind the camera', () => {
    const map = mapFromLines(first)
    expect(imageLine(map, { x: 0, y: 0 }, { x: 9, y: 0 })).toBeNull()
    const [near, far] = imageLine(map, { x: 0, y: 0 }, { x: 0, y: 18 })!
    // The near end of the sideline runs out of the picture, on the same straight line as the clicks.
    expect(near[0]).toBeLessThan(0)
    expect(near[1]).toBeGreaterThan(1080)
    expectOn(near, first.left)
    expect(far[1]).toBeLessThan(667)
  })

  it('gives four corners, some outside the picture, for the other end', () => {
    const map = mapFromLines(second)
    if (!('corners' in map)) throw new Error('expected corners')
    const [nearLeft, nearRight, farRight, farLeft] = map.corners as [Pixel, Pixel, Pixel, Pixel]
    expect(nearLeft[0]).toBeLessThan(0)
    expect(nearRight[0]).toBeGreaterThan(1920)
    expectOn(nearLeft, second.left)
    expectOn(farLeft, second.left)
    expectOn(nearRight, second.right)
    expectOn(farRight, second.right)
    expect(mapProblem(map)).toBeNull()
    const attack = imagePoint(map, { x: 0, y: 6 })
    expect(attack[1]).toBeCloseTo(673, 0)
  })

  it('does not depend on the order of the two cross lines', () => {
    expect(mapFromLines({ ...first, cross: [first.cross[1]!, first.cross[0]!] })).toEqual(mapFromLines(first))
  })

  it('refuses picks that cannot be a court', () => {
    const { left, right, cross } = first
    const [attack, net] = cross as [typeof cross[0], typeof cross[0]]
    expect(() => mapFromLines({ ...first, left: [[0, 790], [3, 789]] })).toThrow('too close')
    expect(() => mapFromLines({ ...first, left: [[300, 759], [900, 759]] })).toThrow('parallel')
    expect(() => mapFromLines({ ...first, left: right, right: left })).toThrow('left sideline must be left')
    expect(() => mapFromLines({ ...first, cross: [{ y: 6, picks: net.picks }, { y: 9, picks: attack.picks }] })).toThrow('must appear below')
    expect(() => mapFromLines({ ...first, cross: [attack, { y: 9, picks: attack.picks }] })).toThrow('must appear below')
    expect(() => mapFromLines({ ...first, cross: [attack, { ...net, y: 6 }] })).toThrow('two different')
  })

  it('saves either form in a project that loads again', () => {
    const project = cloneSample()
    let set = saveCalibration(project.sets[0]!, { start: 0, size, ...mapFromLines(first) })
    const saved = set.calibrations![0]!
    expect(saved.corners).toBeUndefined()
    expect(ProjectSchema.parse(JSON.parse(JSON.stringify({ ...project, sets: [set] }))).sets[0]!.calibrations).toEqual([saved])

    set = saveCalibration(set, { id: saved.id, start: 0, size, ...mapFromLines(second) })
    expect(set.calibrations![0]).toMatchObject({ version: 2 })
    expect(set.calibrations![0]!.points).toBeUndefined()
    expect(set.calibrations![0]!.corners).toHaveLength(4)
    expect(ProjectSchema.safeParse({ ...project, sets: [set] }).success).toBe(true)

    const both = { ...set.calibrations![0]!, points: saved.points }
    expect(ProjectSchema.safeParse({ ...project, sets: [{ ...set, calibrations: [both] }] }).success).toBe(false)
  })
})
