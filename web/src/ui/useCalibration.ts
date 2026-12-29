import { useEffect, useState, type Dispatch, type MouseEvent, type RefObject, type SetStateAction } from 'react'
import {
  activeCalibration,
  confirmEarlierFilm,
  CORNER_NAMES,
  cornersProblem,
  endFollowsNext,
  INTERSECTIONS,
  pointTypes,
  saveCalibration,
  videoClickPatch,
  videoPixel,
  type Endpoint,
  type Pixel,
  type PointType,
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

export type CalibrationControl = ReturnType<typeof useCalibration>

export function useCalibration(input: Input) {
  const { set, rally, contact, time, canEdit, videoRef, corners, setCorners, marking, setMarking } = input
  const [showLines, setShowLines] = useState(true)
  const [newStart, setNewStart] = useState<number | null>(null)
  const [draft, setDraft] = useState<Pixel[] | null>(null)
  const [mode, setMode] = useState<ClickMode | null>(null)
  const active = set ? activeCalibration(set, time) : null

  function reset() {
    setNewStart(null)
    setDraft(null)
    setMode(null)
    setMarking(false)
    setCorners([])
  }

  useEffect(reset, [set?.id, set?.videoId])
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
    if (left > 0) input.onError(`${left} earlier calibrations do not fit this film. Remove them or mark the corners again.`)
    else input.onStatus('Calibrations confirmed for this film. Check that the projected lines sit on the court.')
  }

  function saveCorners(next: Pixel[], start: number | null) {
    const size = filmSize()
    if (!set || !canEdit) return
    if (!size) {
      input.onError('The film has not loaded yet. Wait for the picture, then mark the corners again.')
      return
    }
    const problem = cornersProblem(next)
    if (problem) {
      input.onError(`${problem}. The calibration was not saved.`)
      return
    }
    const now = filmTime()
    const existing =
      start === null ? activeCalibration(set, now) : (set.calibrations ?? []).find((item) => !item.earlierFilm && Math.abs(item.start - start) < 0.001)
    // The first map covers the film from the beginning.
    const from = existing?.start ?? ((set.calibrations ?? []).length === 0 ? 0 : (start ?? 0))
    input.onChange(saveCalibration(set, { id: existing?.id, start: from, corners: next, size }))
    input.onStatus('Calibration saved. Check that the projected lines sit on the court.')
  }

  function onVideoClick(event: MouseEvent<HTMLElement>) {
    const video = videoRef.current
    const size = filmSize()
    if (!video || !set || !canEdit || (!marking && !mode)) return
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
      saveCorners(next, newStart)
      setNewStart(null)
      return
    }
    const current = activeCalibration(set, filmTime())
    if (!current) {
      input.onError('No calibration covers this film time. Mark the four corners first.')
      return
    }
    if (current.width !== size.width || current.height !== size.height) {
      input.onError('This film has a different picture size from the calibration. Mark the four corners again.')
      return
    }
    if (mode?.kind === 'check') {
      const intersection = INTERSECTIONS[mode.index]
      if (!intersection) return
      const others = (current.checks ?? []).filter(
        (item) => item.court.x !== intersection.court.x || item.court.y !== intersection.court.y,
      )
      const checks = [...others, { pixel: rounded, court: intersection.court, name: intersection.name }]
      input.onChange(saveCalibration(set, { id: current.id, start: current.start, corners: current.corners, size, checks }))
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
    cancel: reset,
    togglePlace(endpoint: Endpoint) {
      if (!contact) return
      setMarking(false)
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
      setMode(index === null ? null : { kind: 'check', index })
    },
    saveDraft() {
      if (!draft || !active) return
      saveCorners(draft, active.start)
      setDraft(null)
    },
    filmSize,
    confirmEarlier,
    onVideoClick,
  }
}
