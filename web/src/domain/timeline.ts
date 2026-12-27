import { newId } from '../ids.ts'
import type { Contact, MatchSet, Rally } from '../schema.ts'

export type Interval = { start: number; end: number }

function sortRallies(rallies: Rally[]): Rally[] {
  return [...rallies].sort((a, b) => a.start - b.start || a.end - b.end)
}

function overlaps(a: Interval, b: Interval): boolean {
  return a.start < b.end && b.start < a.end
}

function sanitizeLinks(contacts: Contact[]): Contact[] {
  const ids = new Set(contacts.map((contact) => contact.id))
  return contacts.map((contact) => (contact.nextId && !ids.has(contact.nextId) ? { ...contact, nextId: null } : contact))
}

export function rallyAtTime(set: MatchSet, time: number): Rally | null {
  const hits = set.rallies.filter((rally) => time >= rally.start && time <= rally.end)
  if (hits.length === 0) {
    return null
  }
  return hits.reduce((best, rally) => (rally.start >= best.start ? rally : best))
}

export function insertRally(set: MatchSet, time: number, length = 3): MatchSet {
  const duration = set.duration > 0 ? set.duration : time + length
  const ordered = sortRallies(set.rallies)
  if (ordered.some((rally) => time > rally.start && time < rally.end)) {
    return set
  }
  const previous = [...ordered].reverse().find((rally) => rally.end <= time)
  const next = ordered.find((rally) => rally.start >= time)
  const start = Math.max(0, previous ? Math.max(time, previous.end) : time, 0)
  const endLimit = next ? next.start : duration
  const end = Math.min(duration, start + length, endLimit)
  if (end - start < 0.2) {
    return set
  }
  if (ordered.some((rally) => overlaps(rally, { start, end }))) {
    return set
  }
  const rally: Rally = {
    id: newId(),
    start,
    end,
    winner: null,
    confirmed: false,
    contacts: [],
  }
  return { ...set, rallies: sortRallies([...set.rallies, rally]), complete: false }
}

export function splitRally(set: MatchSet, rallyId: string, time: number): MatchSet {
  const rally = set.rallies.find((item) => item.id === rallyId)
  if (!rally || time <= rally.start + 0.05 || time >= rally.end - 0.05) {
    return set
  }
  const left: Rally = {
    ...rally,
    end: time,
    contacts: sanitizeLinks(rally.contacts.filter((contact) => contact.time < time)),
    confirmed: false,
  }
  const right: Rally = {
    ...rally,
    id: newId(),
    start: time,
    contacts: sanitizeLinks(rally.contacts.filter((contact) => contact.time >= time)),
    confirmed: false,
    winner: null,
  }
  return {
    ...set,
    complete: false,
    rallies: sortRallies(set.rallies.flatMap((item) => (item.id === rallyId ? [left, right] : [item]))),
  }
}

export function mergeWithNext(set: MatchSet, rallyId: string): MatchSet {
  const ordered = sortRallies(set.rallies)
  const index = ordered.findIndex((item) => item.id === rallyId)
  const current = ordered[index]
  const next = ordered[index + 1]
  if (!current || !next) {
    return set
  }
  const merged: Rally = {
    ...current,
    end: next.end,
    contacts: sanitizeLinks([...current.contacts, ...next.contacts].sort((a, b) => a.time - b.time)),
    winner: current.winner && current.winner === next.winner ? current.winner : null,
    confirmed: false,
  }
  return {
    ...set,
    complete: false,
    rallies: ordered.filter((item) => item.id !== next.id).map((item) => (item.id === current.id ? merged : item)),
  }
}

export function trimRally(set: MatchSet, rallyId: string, start: number, end: number): MatchSet {
  const ordered = sortRallies(set.rallies)
  const index = ordered.findIndex((item) => item.id === rallyId)
  const rally = ordered[index]
  if (!rally) {
    return set
  }
  const previous = ordered[index - 1]
  const next = ordered[index + 1]
  const minStart = previous ? previous.end : 0
  const maxEnd = next ? next.start : set.duration || end
  const nextStart = Math.max(minStart, Math.max(0, Math.min(start, end - 0.1)))
  const nextEnd = Math.min(maxEnd, Math.min(set.duration || end, Math.max(end, nextStart + 0.1)))
  if (nextEnd - nextStart < 0.1) {
    return set
  }
  return {
    ...set,
    complete: false,
    rallies: sortRallies(
      set.rallies.map((item) =>
        item.id === rallyId
          ? {
              ...item,
              start: nextStart,
              end: nextEnd,
              contacts: sanitizeLinks(item.contacts.filter((contact) => contact.time >= nextStart && contact.time <= nextEnd)),
              confirmed: false,
            }
          : item,
      ),
    ),
  }
}

export function deleteRally(set: MatchSet, rallyId: string): MatchSet {
  return {
    ...set,
    complete: false,
    rallies: set.rallies.filter((rally) => rally.id !== rallyId),
  }
}

export function applySuggestions(set: MatchSet, intervals: Interval[]): MatchSet {
  const kept = set.rallies
  const proposed: Rally[] = []
  for (const interval of intervals) {
    const start = Math.max(0, interval.start)
    const end = Math.max(start + 0.1, interval.end)
    if (kept.some((rally) => overlaps(rally, { start, end }))) {
      continue
    }
    if (proposed.some((rally) => overlaps(rally, { start, end }))) {
      continue
    }
    proposed.push({
      id: newId(),
      start,
      end,
      winner: null,
      confirmed: false,
      contacts: [],
    })
  }
  return {
    ...set,
    complete: false,
    rallies: sortRallies([...kept, ...proposed]),
  }
}

export function restoreMissingRally(set: MatchSet, start: number, end: number): MatchSet {
  return insertRally({ ...set, rallies: set.rallies }, start, Math.max(0.2, end - start))
}
