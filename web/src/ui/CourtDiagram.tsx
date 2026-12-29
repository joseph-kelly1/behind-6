import { useEffect, useRef, useState, type KeyboardEvent, type MouseEvent, type PointerEvent } from 'react'
import { courtToSvg, SVG, svgToCourt, toDisplayPoint, type CourtView } from '../domain/court.ts'
import { spreadLabels } from '../domain/labels.ts'
import { pathsNearPoint, type HitPath, type SvgPoint } from '../domain/courtHit.ts'
import type { Area, CourtEvent } from '../domain/courtReport.ts'
import type { Contact, Point, Side } from '../schema.ts'

const COLORS: Record<string, string> = {
  kill: '#007151',
  dig: '#184fc7',
  error: '#c6321f',
  block: '#82259d',
  ace: '#007151',
  play: '#d7ece8',
}

export type OpenTarget = 'rally' | 'contact'

export type CourtPath = CourtEvent & {
  /** Contact order, shown in full rally mode. */
  number?: number
  current?: boolean
}

type Props = {
  near: Side
  paths: CourtPath[]
  selectedRallyId: string | null
  selectedContactId: string | null
  view: CourtView
  homeName: string
  awayName: string
  edit: boolean
  drawArea: boolean
  area: Area | null
  describePath: (path: CourtPath) => string
  onOpen: (path: CourtPath, target: OpenTarget) => void
  onShowRally: (path: CourtPath) => void
  onPlace: (point: Point) => void
  onArea: (from: Point, to: Point) => void
}

function pathColor(contact: Contact): string {
  if (contact.skill === 'dig') return COLORS.dig!
  if (contact.skill === 'block') return COLORS.block!
  return COLORS[contact.outcome] ?? COLORS.play!
}

type Drawn = { point: SvgPoint; estimated: boolean }

function drawn(point: Point | null, near: Side, view: CourtView): Drawn | null {
  return point ? { point: courtToSvg(toDisplayPoint(point, near, view)), estimated: point.estimated === true } : null
}

function hitGeometry(path: CourtPath, view: CourtView): HitPath | null {
  const start = drawn(path.shape.start, path.near, view)?.point
  const via = drawn(path.shape.via, path.near, view)?.point
  const end = drawn(path.shape.end, path.near, view)?.point
  const first = start ?? end
  if (!first) return null
  return { rallyId: path.rally.id, contactId: path.key, start: first, via: start ? via : null, end: start ? end ?? null : null }
}

function Path({ path, view, active, dim, label, onOpen }: {
  path: CourtPath
  view: CourtView
  active: boolean
  dim: boolean
  label: string
  onOpen: Props['onOpen']
}) {
  const start = drawn(path.shape.start, path.near, view)
  const via = drawn(path.shape.via, path.near, view)
  const end = drawn(path.shape.end, path.near, view)
  const first = start ?? end
  if (!first) return null
  const ink = pathColor(path.contact)
  const points = [start, via, end].filter((item): item is Drawn => item !== null)
  const segments = start ? points.slice(1).map((to, index) => ({ from: points[index]!, to })) : []
  const last = segments.at(-1)
  const angle = last ? (Math.atan2(last.to.point.y - last.from.point.y, last.to.point.x - last.from.point.x) * 180) / Math.PI : 0
  const estimate = segments.find((segment) => segment.from.estimated || segment.to.estimated)
  const labelAt = estimate
    ? { x: (estimate.from.point.x + estimate.to.point.x) / 2, y: (estimate.from.point.y + estimate.to.point.y) / 2 }
    : first.estimated ? first.point : null
  return (
    <g
      data-rally={path.rally.id}
      data-contact={path.contact.id}
      data-current={path.current ? 'true' : undefined}
      tabIndex={0}
      role="button"
      aria-label={label}
      opacity={dim ? 0.35 : 1}
      onKeyDown={(event: KeyboardEvent<SVGGElement>) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault()
          onOpen(path, event.shiftKey ? 'contact' : 'rally')
        }
      }}
    >
      {segments.map((segment, index) => {
        const d = `M${segment.from.point.x} ${segment.from.point.y} L${segment.to.point.x} ${segment.to.point.y}`
        const dashed = segment.from.estimated || segment.to.estimated
        return (
          <g key={index}>
            <path d={d} stroke="transparent" strokeWidth="6" fill="none" />
            {path.current ? <path d={d} stroke="#ffd447" strokeWidth="11" fill="none" /> : null}
            <path d={d} stroke={ink === COLORS.play ? '#143439' : 'white'} opacity=".65" fill="none" strokeWidth="4.6" />
            <path d={d} data-segment stroke={ink} fill="none" strokeWidth={active ? 3.8 : 2.5} strokeDasharray={dashed ? '7 5' : undefined} />
          </g>
        )
      })}
      {start ? <circle cx={start.point.x} cy={start.point.y} r="4.5" stroke={ink} strokeWidth="2.3" fill="white" /> : null}
      {via ? <rect data-bend x={via.point.x - 4} y={via.point.y - 4} width="8" height="8" fill="white" stroke={COLORS.block} strokeWidth="2" /> : null}
      {last ? <path transform={`translate(${last.to.point.x} ${last.to.point.y}) rotate(${angle})`} d="M0 0L-11 -5L-9 0L-11 5Z" fill={ink} stroke={ink} /> : null}
      {end && path.shape.endKind === 'dig' ? (
        <path d={`M${end.point.x} ${end.point.y - 6}l6 6l-6 6l-6 -6Z`} fill="none" stroke={COLORS.dig} strokeWidth="2">
          <title>Dig contact. An observed endpoint, not a landing spot.</title>
        </path>
      ) : null}
      {!end ? (
        <text data-missing="end" x={first.point.x + 9} y={first.point.y - 6} fill="white" stroke="#143439" strokeWidth="3" paintOrder="stroke" fontSize="11">no endpoint</text>
      ) : null}
      {!start && end ? (
        <g data-missing="start">
          <circle cx={end.point.x} cy={end.point.y} r="4.5" fill="none" stroke={ink} strokeWidth="2.3" strokeDasharray="2 2" />
          <text x={end.point.x + 9} y={end.point.y - 6} fill="white" stroke="#143439" strokeWidth="3" paintOrder="stroke" fontSize="11">no start</text>
        </g>
      ) : null}
      {labelAt ? (
        <text data-estimate x={labelAt.x + 4} y={labelAt.y + 14} fill="white" stroke="#143439" strokeWidth="3" paintOrder="stroke" fontSize="11">estimate</text>
      ) : null}
      {active && last ? <circle cx={last.to.point.x} cy={last.to.point.y} r="9" stroke={ink} strokeWidth="2" fill="none" /> : null}
    </g>
  )
}

export function CourtDiagram({
  near,
  paths,
  selectedRallyId,
  selectedContactId,
  view,
  homeName,
  awayName,
  edit,
  drawArea,
  area,
  describePath,
  onOpen,
  onShowRally,
  onPlace,
  onArea,
}: Props) {
  const leftName = view === 'team' || near === 'home' ? homeName : awayName
  const rightName = view === 'team' || near === 'home' ? awayName : homeName
  const [choices, setChoices] = useState<CourtPath[] | null>(null)
  const anchor = useRef<Point | null>(null)
  const svg = useRef<SVGSVGElement | null>(null)

  // Review sends the coach here to place a point, so bring the court into view.
  useEffect(() => {
    if (!edit) return
    svg.current?.scrollIntoView?.({ block: 'nearest' })
    svg.current?.focus({ preventScroll: true })
  }, [])

  const numbered = paths.flatMap((path) => {
    const first = drawn(path.shape.start, path.near, view) ?? drawn(path.shape.end, path.near, view)
    return path.number && first ? [{ key: path.key, number: path.number, x: first.point.x, y: first.point.y - 9 }] : []
  })
  const spots = spreadLabels(numbered, 14)

  function svgPoint(event: MouseEvent<SVGSVGElement>) {
    const rect = event.currentTarget.getBoundingClientRect()
    return {
      x: ((event.clientX - rect.left) / rect.width) * SVG.width,
      y: ((event.clientY - rect.top) / rect.height) * SVG.height,
    }
  }

  function courtPoint(event: MouseEvent<SVGSVGElement>): Point {
    const point = svgPoint(event)
    return svgToCourt(point.x, point.y)
  }

  function drag(event: PointerEvent<SVGSVGElement>) {
    if (anchor.current) onArea(anchor.current, courtPoint(event))
  }

  function handleClick(event: MouseEvent<SVGSVGElement>) {
    if (drawArea) return
    const point = svgPoint(event)
    if (edit) {
      setChoices(null)
      onPlace(svgToCourt(point.x, point.y))
      return
    }
    const geometry = paths
      .map((path) => hitGeometry(path, view))
      .filter((item): item is HitPath => item !== null)
    const matched = pathsNearPoint(geometry, point)
      .map((hit) => paths.find((path) => path.key === hit.contactId))
      .filter((path): path is CourtPath => path !== undefined)
    if (matched.length === 1 && matched[0]) {
      setChoices(null)
      onOpen(matched[0], event.shiftKey ? 'contact' : 'rally')
      return
    }
    setChoices(matched.length > 1 ? matched : null)
  }

  const from = area ? courtToSvg({ x: area.x1, y: area.y1 }) : null
  const to = area ? courtToSvg({ x: area.x2, y: area.y2 }) : null

  return (
    <div className="court-wrap">
      <svg
        ref={svg}
        tabIndex={-1}
        className={drawArea ? 'court-svg drawing' : 'court-svg'}
        viewBox={`0 0 ${SVG.width} ${SVG.height}`}
        role="group"
        aria-label="Volleyball court with editable paths"
        onClick={handleClick}
        onPointerDown={(event) => {
          if (!drawArea) return
          anchor.current = courtPoint(event)
          event.currentTarget.setPointerCapture?.(event.pointerId)
        }}
        onPointerMove={drag}
        onPointerUp={(event) => {
          drag(event)
          anchor.current = null
        }}
      >
        <defs>
          <pattern id="wood" width="150" height="48" patternUnits="userSpaceOnUse">
            <rect width="150" height="48" fill="#f3cf98" />
            <path d="M0 8H150M0 29H150" stroke="#fff0cf" opacity=".35" strokeWidth="10" />
            <path d="M0 0H150M0 12H150M0 24H150M0 36H150M30 0v12M100 12v12M13 24v12M78 36v12" stroke="#ac733e" opacity=".2" strokeWidth=".8" />
          </pattern>
        </defs>
        <rect width="100%" height="100%" fill="#14575c" />
        <rect x="70" y="55" width="540" height="270" fill="url(#wood)" stroke="white" strokeWidth="3" />
        <path d="M250 55V325M430 55V325M340 55V325" stroke="#fffdf4" strokeWidth="3" />
        <path d="M340 42V338" stroke="#143439" strokeWidth="6" />
        <path d="M340 42V338" stroke="#f4f8fa" strokeDasharray="2 4" strokeWidth="2" />
        <circle cx="340" cy="42" r="5" fill="#fff" stroke="#143439" strokeWidth="2" />
        <circle cx="340" cy="338" r="5" fill="#fff" stroke="#143439" strokeWidth="2" />
        <g textAnchor="middle" letterSpacing="2" fill="white" fontSize="12" fontWeight="600">
          <text x="205" y="31">{leftName.toUpperCase()}</text>
          <text x="475" y="31">{rightName.toUpperCase()}</text>
        </g>
        {from && to ? (
          <rect
            data-area
            x={Math.min(from.x, to.x)}
            y={Math.min(from.y, to.y)}
            width={Math.abs(to.x - from.x)}
            height={Math.abs(to.y - from.y)}
            fill="#ffd447"
            fillOpacity=".25"
            stroke="#143439"
            strokeWidth="2"
            strokeDasharray="5 3"
          />
        ) : null}
        {[...paths].sort((a, b) => Number(a.current ?? false) - Number(b.current ?? false) || b.contact.time - a.contact.time).map((path) => (
          <Path
            key={path.key}
            path={path}
            view={view}
            active={path.rally.id === selectedRallyId && (!selectedContactId || path.contact.id === selectedContactId)}
            dim={paths.some((item) => item.rally.id === selectedRallyId) && path.rally.id !== selectedRallyId}
            label={describePath(path)}
            onOpen={onOpen}
          />
        ))}
        {/* Drawn last so no arrow covers a number. Each path's label already says its number. */}
        <g className="court-numbers" aria-hidden="true">
          {numbered.map((item, index) => (
            <text key={item.key} x={spots[index]!.x} y={spots[index]!.y} textAnchor="middle" fill="white" stroke="#143439" strokeWidth="3" paintOrder="stroke" fontSize="13" fontWeight="700">{item.number}</text>
          ))}
        </g>
      </svg>
      {choices && choices.length > 1 ? (
        <div className="event-list overlap-list" role="list" aria-label="Matching plays">
          <p className="hint">Several paths meet here. Choose the rally and contact to open.</p>
          {choices.map((path) => (
            <div key={path.key} role="listitem" className="event-row">
              <button onClick={() => { setChoices(null); onOpen(path, 'rally') }}>{describePath(path)}</button>
              <EventActions path={path} onOpen={onOpen} onShowRally={(item) => { svg.current?.focus({ preventScroll: true }); setChoices(null); onShowRally(item) }} />
            </div>
          ))}
        </div>
      ) : null}
    </div>
  )
}

export function EventActions({ path, onOpen, onShowRally }: {
  path: CourtPath
  onOpen: Props['onOpen']
  onShowRally: Props['onShowRally']
}) {
  const where = `${path.set.name} rally ${path.rallyNumber}`
  return (
    <>
      <button
        aria-label={`Open contact at ${path.contact.time.toFixed(2)}s in ${where}`}
        onClick={() => onOpen(path, 'contact')}
      >
        Open contact
      </button>
      <button
        aria-label={`Show ${where} on court, from the contact at ${path.contact.time.toFixed(2)}s`}
        onClick={() => onShowRally(path)}
      >
        Show rally on court
      </button>
    </>
  )
}
