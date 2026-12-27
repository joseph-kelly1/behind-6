import { describe, expect, it } from 'vitest'
import { cloneSample } from '../sample.ts'
import { calibratePoint, resolvedEnd, rotatePoint, svgToCourt, courtToSvg } from './court.ts'
import { updateContact } from './project.ts'

describe('court mapping', () => {
  it('maps all four corners onto app metres', () => {
    const corners: Array<[number, number]> = [
      [100, 400],
      [500, 400],
      [460, 80],
      [140, 80],
    ]
    const nearLeft = calibratePoint(corners, [100, 400])
    const nearRight = calibratePoint(corners, [500, 400])
    const farRight = calibratePoint(corners, [460, 80])
    const farLeft = calibratePoint(corners, [140, 80])
    expect(nearLeft.x).toBeCloseTo(0)
    expect(nearLeft.y).toBeCloseTo(0)
    expect(nearRight.x).toBeCloseTo(9)
    expect(nearRight.y).toBeCloseTo(0)
    expect(farRight.x).toBeCloseTo(9)
    expect(farRight.y).toBeCloseTo(18)
    expect(farLeft.x).toBeCloseTo(0)
    expect(farLeft.y).toBeCloseTo(18)
  })

  it('recovers the original point after switching orientation twice', () => {
    const point = { x: 2.4, y: 14.8 }
    const back = rotatePoint(rotatePoint(point))
    expect(back.x).toBeCloseTo(point.x)
    expect(back.y).toBeCloseTo(point.y)
  })

  it('round trips court metres through the SVG layout', () => {
    const point = { x: 4.5, y: 9 }
    const svg = courtToSvg(point)
    const back = svgToCourt(svg.x, svg.y)
    expect(back.x).toBeCloseTo(4.5)
    expect(back.y).toBeCloseTo(9)
  })

  it('moves the attack endpoint when the linked dig moves', () => {
    const project = cloneSample()
    const set = project.sets[0]
    if (!set) {
      throw new Error('missing set')
    }
    const moved = updateContact(set, 'r5', 'c5e', { origin: { x: 7.2, y: 15.1 } })
    const rally = moved.rallies.find((item) => item.id === 'r5')
    const attack = rally?.contacts.find((item) => item.id === 'c5d')
    const dig = rally?.contacts.find((item) => item.id === 'c5e')
    if (!rally || !attack || !dig) {
      throw new Error('missing linked contacts')
    }
    expect(resolvedEnd(attack, rally.contacts)).toEqual({ x: 7.2, y: 15.1 })
    expect(attack.end).toEqual(dig.origin)
  })
})
