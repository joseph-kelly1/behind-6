import type { MatchSet, Rally, Side } from '../schema.ts'
import { rowForRally } from './score.ts'

export const LOOP_BEFORE = 1.5
export const LOOP_AFTER = 1

export function loopWindow(time: number, duration: number): { start: number; end: number } {
  const end = time + LOOP_AFTER
  return { start: Math.max(0, time - LOOP_BEFORE), end: duration > 0 ? Math.min(duration, end) : end }
}

export function rallyForTime(set: MatchSet, time: number): Rally | null {
  return set.rallies.find((rally) => time >= rally.start && time < rally.end)
    ?? set.rallies.find((rally) => time === rally.end)
    ?? null
}

/** The six on court for each team at this rally, after dated lineup changes. */
export function courtSix(set: MatchSet, rallyId: string | null): Record<Side, string[]> {
  const row = rallyId ? rowForRally(set, rallyId) : null
  return {
    home: row?.homeLineup ?? set.homeLineup.slice(0, 6),
    away: row?.awayLineup ?? set.awayLineup.slice(0, 6),
  }
}
