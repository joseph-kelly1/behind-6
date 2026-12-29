import { describe, expect, it } from 'vitest'
import { spreadLabels } from './labels.ts'

describe('court number labels', () => {
  it('separates labels that would sit on each other', () => {
    const spots = [{ x: 100, y: 50 }, { x: 102, y: 52 }, { x: 101, y: 51 }, { x: 300, y: 50 }]
    const placed = spreadLabels(spots, 14)
    expect(placed.map((spot) => spot.x)).toEqual([100, 116, 143, 300])
  })
})
