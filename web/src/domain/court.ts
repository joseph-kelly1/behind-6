import type { Contact, Point, Side } from '../schema.ts'

export const COURT_WIDTH = 9
export const COURT_LENGTH = 18
export const NET_Y = 9

export type CourtView = 'team' | 'camera'

export function rotatePoint(point: Point): Point {
  return { x: COURT_WIDTH - point.x, y: COURT_LENGTH - point.y }
}

export function toDisplayPoint(point: Point, near: Side, view: CourtView): Point {
  if (view === 'camera' || near === 'home') {
    return point
  }
  return rotatePoint(point)
}

export function fromDisplayPoint(point: Point, near: Side, view: CourtView): Point {
  return toDisplayPoint(point, near, view)
}

export function resolvedEnd(contact: Contact, contacts: Contact[]): Point | null {
  if (contact.nextId) {
    const next = contacts.find((item) => item.id === contact.nextId)
    if (next?.origin) {
      return next.origin
    }
  }
  return contact.end
}

export function syncLinkedEnds(contacts: Contact[]): Contact[] {
  return contacts.map((contact) => {
    if (!contact.nextId) {
      return contact
    }
    const next = contacts.find((item) => item.id === contact.nextId)
    if (!next?.origin) {
      return contact
    }
    // The copied point keeps its own record, so it stays right after the link is removed.
    const endSource = next.originSource ?? null
    return (contact.endSource ?? null) === endSource
      ? { ...contact, end: next.origin }
      : { ...contact, end: next.origin, endSource }
  })
}

type Matrix = [
  [number, number, number],
  [number, number, number],
  [number, number, number],
]

function solve(matrix: number[][], values: number[]): number[] {
  const n = values.length
  const a = matrix.map((row, i) => [...row, values[i] ?? 0])

  for (let col = 0; col < n; col += 1) {
    let pivot = col
    for (let row = col + 1; row < n; row += 1) {
      if (Math.abs(a[row]?.[col] ?? 0) > Math.abs(a[pivot]?.[col] ?? 0)) {
        pivot = row
      }
    }
    const current = a[col]
    const swap = a[pivot]
    if (!current || !swap) {
      throw new Error('Calibration matrix is incomplete')
    }
    a[col] = swap
    a[pivot] = current
    const diag = a[col]?.[col] ?? 0
    if (Math.abs(diag) < 1e-10) {
      throw new Error('Those four corners do not form a usable court')
    }
    for (let row = 0; row < n; row += 1) {
      if (row === col) {
        continue
      }
      const factor = (a[row]?.[col] ?? 0) / diag
      for (let k = col; k <= n; k += 1) {
        const target = a[row]
        const source = a[col]
        if (!target || !source) {
          continue
        }
        target[k] = (target[k] ?? 0) - factor * (source[k] ?? 0)
      }
    }
  }

  return a.map((row, i) => (row[n] ?? 0) / (row[i] ?? 1))
}

export function homography(from: Array<[number, number]>, to: Array<[number, number]>): Matrix {
  if (from.length !== 4 || to.length !== 4) {
    throw new Error('Calibration needs four corners')
  }
  const matrix: number[][] = []
  const values: number[] = []
  for (let i = 0; i < 4; i += 1) {
    const src = from[i]
    const dst = to[i]
    if (!src || !dst) {
      throw new Error('Calibration needs four corners')
    }
    const [x, y] = src
    const [u, v] = dst
    matrix.push([x, y, 1, 0, 0, 0, -u * x, -u * y])
    values.push(u)
    matrix.push([0, 0, 0, x, y, 1, -v * x, -v * y])
    values.push(v)
  }
  const h = solve(matrix, values)
  return [
    [h[0] ?? 0, h[1] ?? 0, h[2] ?? 0],
    [h[3] ?? 0, h[4] ?? 0, h[5] ?? 0],
    [h[6] ?? 0, h[7] ?? 0, 1],
  ]
}

export function applyHomography(matrix: Matrix, point: [number, number]): Point {
  const [x, y] = point
  const w = matrix[2][0] * x + matrix[2][1] * y + matrix[2][2]
  if (Math.abs(w) < 1e-10) {
    throw new Error('That image point cannot be mapped onto the court')
  }
  return {
    x: (matrix[0][0] * x + matrix[0][1] * y + matrix[0][2]) / w,
    y: (matrix[1][0] * x + matrix[1][1] * y + matrix[1][2]) / w,
  }
}

export const APP_CORNERS: Array<[number, number]> = [
  [0, 0],
  [COURT_WIDTH, 0],
  [COURT_WIDTH, COURT_LENGTH],
  [0, COURT_LENGTH],
]

export function calibratePoint(corners: Array<[number, number]>, point: [number, number]): Point {
  const matrix = homography(corners, APP_CORNERS)
  return applyHomography(matrix, point)
}

export const SVG = {
  width: 680,
  height: 380,
  padX: 70,
  padY: 55,
  courtW: 540,
  courtH: 270,
}

export function courtToSvg(point: Point): { x: number; y: number } {
  return {
    x: SVG.padX + (point.y / COURT_LENGTH) * SVG.courtW,
    y: SVG.padY + (point.x / COURT_WIDTH) * SVG.courtH,
  }
}

export function svgToCourt(x: number, y: number): Point {
  return {
    x: ((y - SVG.padY) / SVG.courtH) * COURT_WIDTH,
    y: ((x - SVG.padX) / SVG.courtW) * COURT_LENGTH,
  }
}
