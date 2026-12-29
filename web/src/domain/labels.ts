export type LabelSpot = { x: number; y: number }

/** Moves a label to the right until it no longer sits on an earlier one. */
export function spreadLabels(spots: LabelSpot[], gap: number): LabelSpot[] {
  const placed: LabelSpot[] = []
  for (const spot of spots) {
    const next = { ...spot }
    while (placed.some((other) => Math.abs(other.x - next.x) < gap && Math.abs(other.y - next.y) < gap)) next.x += gap
    placed.push(next)
  }
  return placed
}
