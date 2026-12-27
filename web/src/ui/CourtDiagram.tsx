import { useState, type KeyboardEvent, type MouseEvent } from 'react'
import { courtToSvg, resolvedEnd, SVG, svgToCourt, toDisplayPoint, type CourtView } from '../domain/court.ts'
import { pathsNearPoint, type HitPath } from '../domain/courtHit.ts'
import type { Contact, MatchSet, Point, Side } from '../schema.ts'

const COLORS: Record<string, string> = {
  kill: '#007151',
  dig: '#184fc7',
  error: '#c6321f',
  block: '#82259d',
  ace: '#007151',
  play: '#d7ece8',
}

export type CourtPath = {
  rallyId: string
  contact: Contact
  end: Point | null
  near?: Side
}

type Props = {
  set: MatchSet
  paths: CourtPath[]
  selectedRallyId: string | null
  selectedContactId: string | null
  view: CourtView
  homeName: string
  awayName: string
  edit: boolean
  describePath: (path: CourtPath) => string
  onSelect: (rallyId: string, contactId: string) => void
  onPlace: (point: Point) => void
}

function pathColor(contact: Contact): string {
  if (contact.skill === 'dig') return COLORS.dig
  if (contact.skill === 'block') return COLORS.block
  return COLORS[contact.outcome] ?? COLORS.play
}

function toSvg(point: Point, near: Side, view: CourtView) {
  return courtToSvg(toDisplayPoint(point, near, view))
}

function hitGeometry(path: CourtPath, near: Side, view: CourtView): HitPath | null {
  if (!path.contact.origin) {
    return null
  }
  return {
    rallyId: path.rallyId,
    contactId: path.contact.id,
    start: toSvg(path.contact.origin, near, view),
    end: path.end ? toSvg(path.end, near, view) : null,
  }
}

export function CourtDiagram({
  set,
  paths,
  selectedRallyId,
  selectedContactId,
  view,
  homeName,
  awayName,
  edit,
  describePath,
  onSelect,
  onPlace,
}: Props) {
  const leftName = view === 'team' || set.near === 'home' ? homeName : awayName
  const rightName = view === 'team' || set.near === 'home' ? awayName : homeName
  const [choices, setChoices] = useState<CourtPath[] | null>(null)

  function svgPoint(event: MouseEvent<SVGSVGElement>) {
    const svg = event.currentTarget
    const rect = svg.getBoundingClientRect()
    return {
      x: ((event.clientX - rect.left) / rect.width) * SVG.width,
      y: ((event.clientY - rect.top) / rect.height) * SVG.height,
    }
  }

  function handleClick(event: MouseEvent<SVGSVGElement>) {
    const point = svgPoint(event)
    if (edit) {
      setChoices(null)
      onPlace(svgToCourt(point.x, point.y))
      return
    }
    const geometry = paths
      .map((path) => hitGeometry(path, path.near ?? set.near, view))
      .filter((item): item is HitPath => item !== null)
    const hits = pathsNearPoint(geometry, point)
    const matched = hits
      .map((hit) => paths.find((path) => path.contact.id === hit.contactId))
      .filter((path): path is CourtPath => path !== undefined)
    if (matched.length === 1 && matched[0]) {
      setChoices(null)
      onSelect(matched[0].rallyId, matched[0].contact.id)
      return
    }
    if (matched.length > 1) {
      setChoices(matched)
      return
    }
    setChoices(null)
  }

  function choose(path: CourtPath) {
    setChoices(null)
    onSelect(path.rallyId, path.contact.id)
  }

  return (
    <div className="court-wrap">
      <svg
        className="court-svg"
        viewBox={`0 0 ${SVG.width} ${SVG.height}`}
        role="group"
        aria-label="Volleyball court with editable paths"
        onClick={handleClick}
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
        {[...paths].sort((a, b) => b.contact.time - a.contact.time).map((path) => {
          if (!path.contact.origin) {
            return null
          }
          const start = toSvg(path.contact.origin, path.near ?? set.near, view)
          const endPoint = path.end
          const end = endPoint ? toSvg(endPoint, path.near ?? set.near, view) : null
          const active = path.rallyId === selectedRallyId && (!selectedContactId || path.contact.id === selectedContactId)
          const dim = selectedRallyId !== null && path.rallyId !== selectedRallyId
          const ink = pathColor(path.contact)
          const angle = end ? (Math.atan2(end.y - start.y, end.x - start.x) * 180) / Math.PI : 0
          const d = end ? `M${start.x} ${start.y} L${end.x} ${end.y}` : `M${start.x} ${start.y}`
          return (
            <g
              key={path.contact.id}
              data-rally={path.rallyId}
              data-contact={path.contact.id}
              tabIndex={0}
              role="button"
              aria-label={`${path.contact.skill} ${path.contact.outcome}`}
              opacity={dim ? 0.16 : 1}
              onKeyDown={(event: KeyboardEvent<SVGGElement>) => {
                if (event.key === 'Enter' || event.key === ' ') {
                  event.preventDefault()
                  onSelect(path.rallyId, path.contact.id)
                }
              }}
            >
              {end ? <path d={d} stroke="transparent" strokeWidth="6" fill="none" /> : null}
              {end ? <path d={d} stroke="white" opacity=".65" fill="none" strokeWidth="4.6" /> : null}
              {end ? <path d={d} stroke={ink} fill="none" strokeWidth={active ? 3.8 : 2.5} /> : null}
              <circle cx={start.x} cy={start.y} r="4.5" stroke={ink} strokeWidth="2.3" fill="white" />
              {end ? <path transform={`translate(${end.x} ${end.y}) rotate(${angle})`} d="M0 0L-11 -5L-9 0L-11 5Z" fill={ink} stroke={ink} /> : null}
              {active && end ? <circle cx={end.x} cy={end.y} r="9" stroke={ink} strokeWidth="2" fill="none" /> : null}
            </g>
          )
        })}
      </svg>
      {choices && choices.length > 1 ? (
        <div className="event-list overlap-list" role="list" aria-label="Matching plays">
          <p className="hint">Several paths meet here. Choose the rally and contact to open.</p>
          {choices.map((path) => (
            <div key={path.contact.id} role="listitem">
              <button onClick={() => choose(path)}>{describePath(path)}</button>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  )
}

export function pathsForSet(set: MatchSet, contacts: Contact[] | null, rallyId?: string | null, nearByRally?: Record<string, Side>): CourtPath[] {
  const rallies = rallyId ? set.rallies.filter((rally) => rally.id === rallyId) : set.rallies
  return rallies.flatMap((rally) =>
    rally.contacts
      .filter((contact) => (contacts ? contacts.some((item) => item.id === contact.id) : contact.skill === 'attack' || contact.skill === 'serve'))
      .map((contact) => ({
        rallyId: rally.id,
        contact,
        end: resolvedEnd(contact, rally.contacts),
        near: nearByRally?.[rally.id] ?? set.near,
      })),
  )
}
