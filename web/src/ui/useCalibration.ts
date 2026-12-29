import { useEffect, useState, type Dispatch, type MouseEvent, type RefObject, type SetStateAction } from 'react'
import {
  activeCalibration,
  confirmEarlierFilm,
  CORNER_NAMES,
  CROSS_LINES,
  endFollowsNext,
  INTERSECTIONS,
  mapFromLines,
  mapProblem,
  pointTypes,
  saveCalibration,
  videoClickPatch,
  videoPixel,
  type Endpoint,
  type LinePicks,
  type Pixel,
  type PointType,
  type ReferencePoint,
} from '../domain/calibration.ts'
import { updateContact } from '../domain/project.ts'
import type { Contact, MatchSet, Rally } from '../schema.ts'

type Input = {
  set: MatchSet | null
  rally: Rally | null
  contact: Contact | null
  time: number
  canEdit: boolean
  videoRef: RefObject<HTMLVideoElement | null>
  corners: Pixel[]
  setCorners: Dispatch<SetStateAction<Pixel[]>>
  marking: boolean
  setMarking: (value: boolean) => void
  onChange: (next: MatchSet) => void
  onStatus: (message: string) => void
  onError: (message: string) => void
}

export type ClickMode = { kind: 'place'; endpoint: Endpoint; pointType: PointType } | { kind: 'check'; index: number }

/** Court line marking. `cross` holds the y of the two chosen lines. */
export type LineMarking = { cross: [number, number]; clicks: Pixel[]; start: number | null }

export const LINE_CLICKS = 8

export function lineNames(cross: [number, number]): string[] {
  return ['left sideline', 'right sideline', ...cross.map((y) => CROSS_LINES.find((line) => line.y === y)!.name)]
}

/** What the next click is, or null when all eight are in. */
export function nextLineClick({ cross, clicks }: LineMarking): string | null {
  if (clicks.length >= LINE_CLICKS) return null
  const which = clicks.length % 2 === 0 ? 'first' : 'second'
  return `Click ${clicks.length + 1} of ${LINE_CLICKS}: ${which} point on the ${lineNames(cross)[Math.floor(clicks.length / 2)]}.`
}

export type CalibrationControl = ReturnType<typeof useCalibration>

export function useCalibration(input: Input) {
  const { set, rally, contact, time, canEdit, videoRef, corners, setCorners, marking, setMarking } = input
  const [showLines, setShowLines] = useState(true)
  const [newStart, setNewStart] = useState<number | null>(null)
  const [draft, setDraft] = useState<Pixel[] | null>(null)
  const [mode, setMode] = useState<ClickMode | null>(null)
  const [lines, setLines] = useState<LineMarking | null>(null)
  const active = set ? activeCalibration(set, time) : null

  function reset() {
    setNewStart(null)
    setDraft(null)
    setMode(null)
    setLines(null)
    setMarking(false)
    setCorners([])
  }

  useEffect(reset, [set?.id, set?.videoId])
  // The court view can start corner marking without this hook.
  useEffect(() => {
    if (marking) setLines(null)
  }, [marking])
  useEffect(() => setDraft(null), [active?.id, active?.version])
  useEffect(() => setMode((current) => (current?.kind === 'place' ? null : current)), [contact?.id])

  function filmSize() {
    const video = videoRef.current
    return video && video.videoWidth > 0 ? { width: video.videoWidth, height: video.videoHeight } : null
  }

  /** The film time shown now. The video element is ahead of React state while it plays. */
  function filmTime() {
    const value = videoRef.current?.currentTime ?? time
    return set && set.duration > 0 ? Math.min(value, set.duration) : value
  }

  function startMarking(here: boolean) {
    reset()
    setNewStart(here ? filmTime() : null)
    setMarking(true)
  }

  function confirmEarlier() {
    const size = filmSize()
    if (!set || !canEdit) return
    if (!size) {
      input.onError('The film has not loaded yet. Wait for the picture, then confirm again.')
      return
    }
    const next = confirmEarlierFilm(set, size)
    input.onChange(next)
    const left = (next.calibrations ?? []).filter((item) => item.earlierFilm).length
    if (left > 0) input.onError(`${left} earlier calibrations do not fit this film. Remove them or calibrate again.`)
    else input.onStatus('Calibrations confirmed for this film. Check that the projected lines sit on the court.')
  }

  function saveMap(map: { corners?: Pixel[]; points?: ReferencePoint[] }, start: number | null): boolean {
    const size = filmSize()
    if (!set || !canEdit) return false
    if (!size) {
      input.onError('The film has not loaded yet. Wait for the picture, then mark the court again.')
      return false
    }
    const problem = mapProblem(map)
    if (problem) {
      input.onError(`${problem}. The calibration was not saved.`)
      return false
    }
    const now = filmTime()
    const existing =
      start === null ? activeCalibration(set, now) : (set.calibrations ?? []).find((item) => !item.earlierFilm && Math.abs(item.start - start) < 0.001)
    // The first map covers the film from the beginning.
    const from = existing?.start ?? ((set.calibrations ?? []).length === 0 ? 0 : (start ?? 0))
    input.onChange(saveCalibration(set, { id: existing?.id, start: from, ...map, size }))
    input.onStatus('Calibration saved. Check that the projected lines sit on the court.')
    return true
  }

  function addLineClick(marked: LineMarking, pixel: Pixel, size: { width: number; height: number }) {
    if (marked.clicks.length >= LINE_CLICKS) return
    const clicks = [...marked.clicks, pixel]
    setLines({ ...marked, clicks })
    if (clicks.length < LINE_CLICKS) return
    const pair = (index: number): LinePicks => [clicks[index * 2]!, clicks[index * 2 + 1]!]
    try {
      const map = mapFromLines({
        left: pair(0),
        right: pair(1),
        cross: [{ y: marked.cross[0], picks: pair(2) }, { y: marked.cross[1], picks: pair(3) }],
        size,
      })
      if (saveMap(map, marked.start)) setLines(null)
    } catch (problem) {
      // The clicks stay, so the reviewer can undo the wrong ones.
      input.onError(`${(problem as Error).message}. The calibration was not saved.`)
    }
  }

  function onVideoClick(event: MouseEvent<HTMLElement>) {
    const video = videoRef.current
    const size = filmSize()
    if (!video || !set || !canEdit || (!marking && !mode && !lines)) return
    if (!size) {
      input.onError('The film has not loaded yet.')
      return
    }
    const pixel = videoPixel(event, video.getBoundingClientRect(), size)
    if (!pixel) return
    const rounded: Pixel = [Math.round(pixel[0] * 100) / 100, Math.round(pixel[1] * 100) / 100]
    if (marking) {
      const next = [...corners, rounded]
      if (next.length < 4) {
        setCorners(next)
        return
      }
      setMarking(false)
      setCorners([])
      saveMap({ corners: next }, newStart)
      setNewStart(null)
      return
    }
    if (lines) {
      addLineClick(lines, rounded, size)
      return
    }
    const current = activeCalibration(set, filmTime())
    if (!current) {
      input.onError('No calibration covers this film time. Calibrate the camera first.')
      return
    }
    if (current.width !== size.width || current.height !== size.height) {
      input.onError('This film has a different picture size from the calibration. Calibrate the camera again.')
      return
    }
    if (mode?.kind === 'check') {
      const intersection = INTERSECTIONS[mode.index]
      if (!intersection) return
      const others = (current.checks ?? []).filter(
        (item) => item.court.x !== intersection.court.x || item.court.y !== intersection.court.y,
      )
      const checks = [...others, { pixel: rounded, court: intersection.court, name: intersection.name }]
      input.onChange(saveCalibration(set, { id: current.id, start: current.start, corners: current.corners, points: current.points, size, checks }))
      setMode(null)
      return
    }
    if (mode?.kind !== 'place' || !rally || !contact) return
    if (mode.endpoint === 'end' && mode.pointType !== 'ball' && endFollowsNext(contact, rally.contacts)) {
      input.onError('This end follows the next contact. Move that contact instead.')
      return
    }
    const patch = videoClickPatch({
      endpoint: mode.endpoint,
      pointType: mode.pointType,
      pixel: rounded,
      time: filmTime(),
      calibration: current,
    })
    if (!patch) {
      input.onError('That spot is above the horizon of the floor. Click a point on the floor.')
      return
    }
    input.onChange(updateContact(set, rally.id, contact.id, patch))
    input.onStatus(mode.pointType === 'ball' ? 'Ball position saved.' : `Saved the ${mode.endpoint} from the video.`)
    setMode(null)
  }

  return {
    set,
    rally,
    contact,
    canEdit,
    active,
    showLines,
    setShowLines,
    marking,
    markedCorners: corners,
    nextCornerName: CORNER_NAMES[corners.length],
    draft,
    setDraft,
    mode,
    startMarking,
    lines,
    startLines(here: boolean) {
      reset()
      setLines({ cross: [6, 9], clicks: [], start: here ? filmTime() : null })
    },
    /** Choosing another line drops the clicks made on the cross lines. */
    setCrossLine(index: 0 | 1, y: number) {
      setLines((current) => {
        if (!current) return current
        const cross: [number, number] = [...current.cross]
        cross[index] = y
        return { ...current, cross, clicks: current.clicks.slice(0, 4) }
      })
    },
    undoLineClick() {
      setLines((current) => current && { ...current, clicks: current.clicks.slice(0, -1) })
    },
    cancel: reset,
    togglePlace(endpoint: Endpoint) {
      if (!contact) return
      setMarking(false)
      setLines(null)
      setMode((current) =>
        current?.kind === 'place' && current.endpoint === endpoint
          ? null
          : { kind: 'place', endpoint, pointType: pointTypes(contact.skill, endpoint)[0]! },
      )
    },
    setPointType(pointType: PointType) {
      setMode((current) => (current?.kind === 'place' ? { ...current, pointType } : current))
    },
    pickCheck(index: number | null) {
      setMarking(false)
      setLines(null)
      setMode(index === null ? null : { kind: 'check', index })
    },
    saveDraft() {
      if (!draft || !active) return
      saveMap({ corners: draft }, active.start)
      setDraft(null)
    },
    filmSize,
    confirmEarlier,
    onVideoClick,
  }
}
