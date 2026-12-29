import { useEffect, useState, type KeyboardEvent, type PointerEvent, type RefObject } from 'react'
import { CORNER_NAMES, COURT_LINES, INTERSECTIONS, imageLine, mapProblem, videoPixel, type Pixel } from '../domain/calibration.ts'
import { nextLineClick, type CalibrationControl } from './useCalibration.ts'

const ARROWS: Record<string, Pixel> = { ArrowLeft: [-1, 0], ArrowRight: [1, 0], ArrowUp: [0, -1], ArrowDown: [0, 1] }

type Box = { left: number; top: number; width: number; height: number; filmWidth: number; filmHeight: number }

function outside(corner: Pixel | undefined, box: Box): boolean {
  return !corner || corner[0] < 0 || corner[1] < 0 || corner[0] > box.filmWidth || corner[1] > box.filmHeight
}

function useVideoBox(videoRef: RefObject<HTMLVideoElement | null>): Box | null {
  const [box, setBox] = useState<Box | null>(null)
  useEffect(() => {
    const video = videoRef.current
    if (!video) return
    const measure = () =>
      setBox({
        left: video.offsetLeft,
        top: video.offsetTop,
        width: video.offsetWidth,
        height: video.offsetHeight,
        filmWidth: video.videoWidth,
        filmHeight: video.videoHeight,
      })
    measure()
    video.addEventListener('loadedmetadata', measure)
    window.addEventListener('resize', measure)
    const observer = typeof ResizeObserver === 'undefined' ? null : new ResizeObserver(measure)
    observer?.observe(video)
    // The video is centred, so it can move without changing size when the area around it grows.
    if (video.parentElement) observer?.observe(video.parentElement)
    return () => {
      video.removeEventListener('loadedmetadata', measure)
      window.removeEventListener('resize', measure)
      observer?.disconnect()
    }
  }, [videoRef])
  return box
}

export function CalibrationOverlay({ control, videoRef }: { control: CalibrationControl; videoRef: RefObject<HTMLVideoElement | null> }) {
  const box = useVideoBox(videoRef)
  const { active, draft, marking, markedCorners, showLines } = control
  if (!box || !box.filmWidth) return null
  const { mode, lines } = control
  const instruction = lines
    ? (nextLineClick(lines) ?? 'Undo a click or cancel.')
    : marking
    ? `Click the ${control.nextCornerName} floor corner.`
    : mode?.kind === 'check'
      ? `Click ${INTERSECTIONS[mode.index]?.name.toLowerCase()}.`
      : mode?.kind === 'place'
        ? `Click the ${mode.endpoint} on the film.`
        : null
  const map = marking || lines ? null : draft ? { corners: draft } : active
  const drawLines = map && (showLines || draft) && !mapProblem(map)
  const radius = Math.max(box.filmWidth, box.filmHeight) / 100

  function move(index: number, pixel: Pixel) {
    control.setDraft((current) => current?.map((corner, i) => (i === index ? pixel : corner)) ?? null)
  }

  function onKeyDown(event: KeyboardEvent, index: number) {
    const arrow = ARROWS[event.key]
    const corner = draft?.[index]
    if (!arrow || !corner) return
    event.preventDefault()
    event.stopPropagation()
    const step = event.shiftKey ? 10 : 1
    move(index, [corner[0] + arrow[0] * step, corner[1] + arrow[1] * step])
  }

  function onPointerMove(event: PointerEvent<SVGCircleElement>, index: number) {
    const video = videoRef.current
    if (!video || !event.currentTarget.hasPointerCapture(event.pointerId)) return
    const pixel = videoPixel(event, video.getBoundingClientRect(), { width: video.videoWidth, height: video.videoHeight })
    if (pixel) move(index, pixel)
  }

  return (
    <>
    {instruction ? <p className="video-instruction" aria-hidden="true">{instruction}</p> : null}
    <svg
      className="calibration-overlay"
      viewBox={`0 0 ${box.filmWidth} ${box.filmHeight}`}
      preserveAspectRatio="xMidYMid meet"
      style={{ position: 'absolute', left: box.left, top: box.top, width: box.width, height: box.height, pointerEvents: 'none', overflow: 'visible' }}
    >
      {/* The nested svg cuts lines off at the edge of the picture. */}
      <svg width={box.filmWidth} height={box.filmHeight} overflow="hidden">
        {drawLines ? (
          <g data-testid="court-lines" stroke="#ffe14d" strokeWidth="2" vectorEffect="non-scaling-stroke">
            {COURT_LINES.map((line) => {
              const ends = imageLine(map, line.from, line.to)
              if (!ends) return null
              const [[x1, y1], [x2, y2]] = ends
              return <line key={line.name} data-line={line.name} x1={x1} y1={y1} x2={x2} y2={y2} />
            })}
          </g>
        ) : null}
        {lines?.clicks.map(([x, y], index) => {
          const previous = index % 2 === 1 ? lines.clicks[index - 1]! : null
          // Draw the whole line through the two clicks. The reach is far beyond the picture.
          const reach = previous ? (box.filmWidth * 4) / (Math.hypot(x - previous[0], y - previous[1]) || 1) : 0
          return (
            <g key={index}>
              {previous ? (
                <line
                  data-testid="picked-line"
                  x1={previous[0] - (x - previous[0]) * reach}
                  y1={previous[1] - (y - previous[1]) * reach}
                  x2={x + (x - previous[0]) * reach}
                  y2={y + (y - previous[1]) * reach}
                  stroke="#ffe14d"
                  strokeWidth={radius / 5}
                />
              ) : null}
              <circle data-testid="picked-point" cx={x} cy={y} r={radius / 2} fill="#ffe14d" stroke="#071114" />
            </g>
          )
        })}
      </svg>
      {marking
        ? markedCorners.map(([x, y], index) => (
            <circle key={index} cx={x} cy={y} r={radius / 2} fill="#ffe14d" stroke="#071114" />
          ))
        : null}
      {draft
        ? draft.map(([x, y], index) =>
            // A corner that was saved outside the picture cannot be dragged.
            outside(active?.corners?.[index], box) ? null : (
            <circle
              key={index}
              cx={x}
              cy={y}
              r={radius}
              fill="rgba(255, 225, 77, 0.45)"
              stroke="#071114"
              strokeWidth="2"
              tabIndex={0}
              role="button"
              aria-label={`Corner ${CORNER_NAMES[index]}. Arrow keys move it.`}
              style={{ pointerEvents: 'all', cursor: 'grab', touchAction: 'none' }}
              onClick={(event) => event.stopPropagation()}
              onKeyDown={(event) => onKeyDown(event, index)}
              onPointerDown={(event) => event.currentTarget.setPointerCapture(event.pointerId)}
              onPointerMove={(event) => onPointerMove(event, index)}
            />
            ),
          )
        : null}
    </svg>
    </>
  )
}
