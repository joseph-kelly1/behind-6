import type { Rally } from '../schema.ts'

export const CONTACT_LEAD = 1
export const CONTACT_TAIL = 2

export type ClipWindow = { start: number; end: number }

/** The film to play when a play is opened from the court. A duration of 0 means the length is unknown. */
export function contactClip(time: number, duration: number): ClipWindow {
  const end = time + CONTACT_TAIL
  return { start: Math.max(0, time - CONTACT_LEAD), end: duration > 0 ? Math.min(duration, end) : end }
}

export function rallyClip(rally: Rally): ClipWindow {
  return { start: rally.start, end: rally.end }
}
