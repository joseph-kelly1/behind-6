import { useState } from 'react'
import { fromDisplayPoint, type CourtView } from '../domain/court.ts'
import {
  areaCounts,
  areaPoint,
  areaSentence,
  attackCounts,
  contactAtTime,
  countOf,
  courtEvents,
  EMPTY_AREA,
  rateLabel,
  type Area,
  type AreaText,
  type CourtEvent,
  type CourtSelection,
} from '../domain/courtReport.ts'
import type { FilterCriteria } from '../domain/filters.ts'
import { playerLabel } from '../domain/project.ts'
import type { MatchSet, Point, Project, SavedFilter, Side, Skill } from '../schema.ts'
import { CourtDiagram, EventActions, type CourtPath, type OpenTarget } from './CourtDiagram.tsx'
import { CourtFilters } from './CourtFilters.tsx'

const SKILL_OPTIONS: Array<[Skill, string]> = [
  ['attack', 'Attacks'],
  ['serve', 'Serves'],
  ['reception', 'Receptions'],
  ['set', 'Sets'],
  ['block', 'Blocks'],
  ['dig', 'Digs'],
]

const AREA_FIELDS: Array<[keyof AreaText, string]> = [
  ['x1', 'Area across from (m)'],
  ['x2', 'Area across to (m)'],
  ['y1', 'Area along from (m)'],
  ['y2', 'Area along to (m)'],
]

function parseArea(text: AreaText): Area | null {
  const entries = AREA_FIELDS.map(([key]) => (text[key].trim() === '' ? NaN : Number(text[key])))
  if (!entries.every(Number.isFinite)) return null
  const [x1, x2, y1, y2] = entries as [number, number, number, number]
  return { x1, x2, y1, y2 }
}

type Props = {
  project: Project
  set: MatchSet
  selection: CourtSelection
  view: CourtView
  edit: boolean
  canEdit: boolean
  near: Side
  rallyId: string | null
  contactId: string | null
  playhead: number
  onSelection: (next: CourtSelection) => void
  onView: (view: CourtView) => void
  onEdit: (edit: boolean) => void
  onOpen: (setId: string, rallyId: string, contactId: string, target: OpenTarget) => void
  onFocusRally: (setId: string, rallyId: string, time: number) => void
  onSaveFilter: (name: string, criteria: FilterCriteria) => void
  onSet: (setId: string) => void
  onPlace: (point: Point) => void
  /** What a court click places while editing, or null when no contact is selected. */
  placing: string | null
}

export function CourtReport({
  project,
  set,
  selection,
  view,
  edit,
  canEdit,
  near,
  rallyId,
  contactId,
  playhead,
  onSelection,
  onView,
  onEdit,
  onOpen,
  onFocusRally,
  onSaveFilter,
  onSet,
  onPlace,
  placing,
}: Props) {
  const [drawArea, setDrawArea] = useState(false)
  const { criteria, wholeMatch, fullRally } = selection
  const scoped: FilterCriteria = { ...criteria, setId: wholeMatch ? undefined : set.id }
  const selected = courtEvents(project, scoped)
  const rallyChoices = [...new Map(selected.map((event) => [`${event.set.id}/${event.rally.id}`, event])).values()]
  const shownRally = rallyChoices.find((event) => event.set.id === set.id && event.rally.id === rallyId) ?? rallyChoices[0]
  const current = shownRally ? contactAtTime(shownRally.rally, playhead) : null
  const paths: CourtPath[] = fullRally
    ? shownRally
      ? courtEvents(project, { setId: shownRally.set.id })
          .filter((event) => event.rally.id === shownRally.rally.id)
          .map((event, index) => ({ ...event, number: index + 1, current: event.contact.id === current?.id }))
      : []
    : selected
  const covers = !criteria.skill || criteria.skill === 'attack'
  const counts = attackCounts(selected)
  const area = parseArea(selection.area)

  const notesFor = (path: CourtPath) =>
    [
      !path.shape.start && !path.shape.end ? 'not located' : !path.shape.start ? 'no start' : !path.shape.end ? 'no endpoint' : null,
      [path.shape.start, path.shape.via, path.shape.end].some((point) => point?.estimated) ? 'estimate' : null,
      path.shape.endKind === 'dig' ? 'dig is the observed endpoint' : null,
      path.shape.endKind === 'block' ? 'off the block' : null,
      path.rally.confirmed ? null : 'unconfirmed',
      path.rally.winner === 'replay' ? 'replay, not counted' : null,
    ].filter((note): note is string => note !== null)
  const whereFor = (path: CourtPath) => `${wholeMatch ? `${path.set.name} · ` : ''}Rally ${path.rallyNumber}`
  const describe = (path: CourtPath) =>
    [
      whereFor(path),
      `${path.contact.time.toFixed(2)}s`,
      path.contact.skill,
      path.contact.outcome,
      playerLabel(project, path.contact.team, path.contact.playerId),
      ...notesFor(path),
    ].join(' · ')

  const open = (path: CourtEvent, target: OpenTarget) => onOpen(path.set.id, path.rally.id, path.contact.id, target)
  const showRally = (path: CourtEvent) => {
    onSelection({ ...selection, fullRally: true })
    onFocusRally(path.set.id, path.rally.id, path.contact.time)
  }
  const change = (patch: Partial<CourtSelection>) => onSelection({ ...selection, ...patch })
  const teamButton = (team: Side | undefined, label: string) => (
    <button aria-pressed={criteria.team === team} onClick={() => change({ criteria: { ...criteria, team } })}>{label}</button>
  )

  function chooseSkill(value: string) {
    if (value === 'rally') {
      change({ fullRally: true })
      return
    }
    change({ fullRally: false, criteria: { ...criteria, skill: value === 'all' ? undefined : (value as Skill) } })
  }

  function loadFilter(filter: SavedFilter) {
    const { setId, confirmedOnly: _, ...rest } = filter.criteria as FilterCriteria
    const known = project.sets.some((item) => item.id === setId)
    change({ criteria: rest, wholeMatch: !known, fullRally: false })
    if (known && setId) onSet(setId)
  }

  function dragArea(from: Point, to: Point) {
    const a = areaPoint(from, near, view)
    const b = areaPoint(to, near, view)
    const text = (value: number) => String(Math.round(value * 10) / 10)
    change({
      area: {
        x1: text(Math.min(a.x, b.x)),
        x2: text(Math.max(a.x, b.x)),
        y1: text(Math.min(a.y, b.y)),
        y2: text(Math.max(a.y, b.y)),
      },
    })
  }

  let drawnArea: Area | null = null
  if (area) {
    const a = areaPoint({ x: area.x1, y: area.y1 }, near, view)
    const b = areaPoint({ x: area.x2, y: area.y2 }, near, view)
    drawnArea = { x1: a.x, y1: a.y, x2: b.x, y2: b.y }
  }
  const inArea = area ? areaCounts(selected, area) : null

  return (
    <>
      <div className="row court-toolbar">
        <div className="nav">
          {teamButton('home', `${project.home.name} paths`)}
          {teamButton('away', `${project.away.name} paths`)}
          {teamButton(undefined, 'Both sides')}
        </div>
        <div className="row">
          <select aria-label="Path skill" value={fullRally ? 'rally' : criteria.skill ?? 'all'} onChange={(event) => chooseSkill(event.target.value)}>
            {SKILL_OPTIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}
            <option value="all">All contacts</option>
            <option value="rally">Full rally</option>
          </select>
          <button aria-pressed={view === 'team'} onClick={() => onView('team')}>Team view</button>
          <button aria-pressed={view === 'camera'} onClick={() => onView('camera')}>Camera view</button>
          <button aria-pressed={edit} onClick={() => { setDrawArea(false); onEdit(!edit) }} disabled={!canEdit}>{edit ? 'Editing court' : 'Edit court points'}</button>
        </div>
      </div>
      <CourtFilters
        project={project}
        criteria={criteria}
        wholeMatch={wholeMatch}
        canSave={canEdit}
        onCriteria={(next) => change({ criteria: next })}
        onWholeMatch={(next) => change({ wholeMatch: next })}
        onSave={(name) => onSaveFilter(name, scoped)}
        onLoad={loadFilter}
        onClear={() => change({ criteria: { skill: criteria.skill } })}
      />
      <p role="status" data-testid="court-selection">
        {countOf(selected.length, 'contact')} in {rallyChoices.length} {rallyChoices.length === 1 ? 'rally' : 'rallies'} selected.
        {fullRally ? ' Full rally draws one of those rallies. The counts cover all of them.' : ''}
      </p>
      {fullRally && shownRally ? (
        <div className="row court-saved">
          <label className="field">Rally
            <select
              aria-label="Court rally"
              value={`${shownRally.set.id}/${shownRally.rally.id}`}
              onChange={(event) => {
                const next = rallyChoices.find((item) => `${item.set.id}/${item.rally.id}` === event.target.value)
                if (next) onFocusRally(next.set.id, next.rally.id, next.rally.start)
              }}
            >
              {rallyChoices.map((item) => (
                <option key={`${item.set.id}/${item.rally.id}`} value={`${item.set.id}/${item.rally.id}`}>
                  {item.set.name} rally {item.rallyNumber}
                </option>
              ))}
            </select>
          </label>
          <label className="field">Film time {playhead.toFixed(2)}s
            <input
              type="range"
              aria-label="Film time"
              min={shownRally.rally.start}
              max={shownRally.rally.end}
              step={0.05}
              value={Math.min(shownRally.rally.end, Math.max(shownRally.rally.start, playhead))}
              onChange={(event) => onFocusRally(shownRally.set.id, shownRally.rally.id, Number(event.target.value))}
            />
          </label>
        </div>
      ) : null}
      {edit && canEdit ? (
        <p className="banner" role="status">
          {placing ? `Click the court to place the ${placing}.` : 'Select a contact in Review first. Then click the court to place it.'}
        </p>
      ) : null}
      <CourtDiagram
        near={near}
        paths={paths}
        selectedRallyId={fullRally ? null : rallyId}
        selectedContactId={fullRally ? null : contactId}
        view={view}
        homeName={project.home.name}
        awayName={project.away.name}
        edit={edit && canEdit}
        drawArea={drawArea}
        area={drawnArea}
        describePath={(path) => (path.number ? `${path.number}. ${describe(path)}` : describe(path))}
        onOpen={open}
        onShowRally={showRally}
        onPlace={(point) => onPlace(fromDisplayPoint(point, near, view))}
        onArea={dragArea}
      />
      <p className="hint">
        Open circles mark the hit. Arrows end at the next contact or the floor. A square marks a block touch and a diamond marks a dig contact.
        Dashed lines are estimates. Select a path to open its rally. Hold Shift with Enter or a click to open the contact. Moving a linked dig moves the attack endpoint.
      </p>

      <section className="stack court-counts" aria-label="Attack counts and area">
        {covers ? (
          <>
            <div className="table-wrap"><table>
              <thead><tr><th>Attacks</th><th>Mapped</th><th>Unmapped</th><th>Kills</th><th>Kill rate</th></tr></thead>
              <tbody>
                <tr>
                  <td>{counts.attacks}</td>
                  <td>{counts.mapped}</td>
                  <td>{counts.unmapped}</td>
                  <td>{counts.kills}</td>
                  <td>{rateLabel(counts.kills, counts.attacks)}</td>
                </tr>
              </tbody>
            </table></div>
            {counts.unconfirmed ? <p className="hint">{countOf(counts.unconfirmed, 'unconfirmed attack')} drawn but not counted.</p> : null}
            <div className="row court-area-fields">
              <button aria-pressed={drawArea} onClick={() => { setDrawArea(!drawArea); if (!drawArea) onEdit(false) }}>Draw area</button>
              {AREA_FIELDS.map(([key, label]) => (
                <label key={key} className="field">{label}
                  <input
                    type="number"
                    step={0.5}
                    aria-label={label}
                    value={selection.area[key]}
                    onChange={(event) => change({ area: { ...selection.area, [key]: event.target.value } })}
                  />
                </label>
              ))}
              <button onClick={() => change({ area: EMPTY_AREA })}>Clear area</button>
            </div>
            <p className="hint">
              Area metres are team view metres. Across runs 0 to 9. Along runs 0 to 18 with the net at 9 and {project.home.name} under 9.
              {view === 'camera' ? ' The camera view draws the area for the court ends in the selected rally. Counts do not change with the view.' : ''}
            </p>
            {inArea ? (
              <div role="status" data-testid="court-area-result">
                <p>{areaSentence(inArea)}</p>
                {inArea.digEnds ? <p className="hint">{countOf(inArea.digEnds, 'attack')} here ended at a dig contact. That is an observed endpoint, not a landing spot.</p> : null}
                {inArea.estimated ? <p className="hint">{countOf(inArea.estimated, 'endpoint')} here {inArea.estimated === 1 ? 'is an estimate' : 'are estimates'}.</p> : null}
              </div>
            ) : <p className="hint">Draw a rectangle on the court or enter all four numbers.</p>}
          </>
        ) : <p className="hint">Attack counts and areas show when the skill is Attacks, All contacts or Full rally.</p>}
      </section>

      <ul className="event-list court-events" aria-label="Court events">
        {paths.map((path) => (
          <li key={path.key} className="event-row" aria-current={path.current ? 'true' : undefined}>
            <button onClick={() => open(path, 'rally')}>
              {path.number ? `${path.number}. ` : ''}Open rally at {path.contact.time.toFixed(1)}s · {path.contact.skill} · {path.contact.outcome} · {playerLabel(project, path.contact.team, path.contact.playerId)}
              <span className="hint"> · {[whereFor(path), ...notesFor(path)].join(' · ')}</span>
            </button>
            <EventActions path={path} onOpen={open} onShowRally={showRally} />
          </li>
        ))}
      </ul>
    </>
  )
}
