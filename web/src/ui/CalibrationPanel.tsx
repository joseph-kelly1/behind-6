import {
  checkError,
  CROSS_LINES,
  endFollowsNext,
  INTERSECTIONS,
  keep,
  needsReview,
  pointTypes,
  recompute,
  removeCalibration,
  unknownPatch,
  type Endpoint,
  type PointType,
} from '../domain/calibration.ts'
import { updateContact } from '../domain/project.ts'
import type { Contact, MatchSet } from '../schema.ts'
import { nextLineClick, type CalibrationControl } from './useCalibration.ts'

const TYPE_LABELS: Record<PointType, string> = {
  floor: 'Floor point',
  takeoff: 'Takeoff estimate',
  ball: 'Ball in the air (pixel only)',
}

type Props = {
  control: CalibrationControl
  onChange: (next: MatchSet) => void
  onOpen: (rallyId: string, contactId: string, time: number) => void
}

function describe(contact: Contact, endpoint: Endpoint): string {
  const point = contact[endpoint]
  if (!point) return 'unknown'
  const source = endpoint === 'origin' ? contact.originSource : contact.endSource
  const at = `${point.x.toFixed(2)}, ${point.y.toFixed(2)} m`
  if (!source) return at
  return [
    at,
    TYPE_LABELS[source.pointType].toLowerCase(),
    source.from === 'videoClick' ? `video click, calibration version ${source.calibrationVersion}` : 'court click',
    ...(source.review === 'needsReview' ? ['Needs review'] : []),
  ].join(' · ')
}

export function CalibrationPanel({ control, onChange, onOpen }: Props) {
  const { set, rally, contact, canEdit, active, mode, draft, marking, lines } = control
  if (!set) return null
  const calibrations = set.calibrations ?? []
  const stale = needsReview(set)
  const offScreen = (active?.corners ?? []).filter(([x, y]) => x < 0 || y < 0 || x > active!.width || y > active!.height).length
  const markAgain = <button disabled={!canEdit || !set.videoId} onClick={() => control.startLines(false)}>Mark court lines again</button>

  return (
    <section className="stack" aria-label="Court calibration">
      <strong>Court calibration</strong>
      {!set.videoId ? <p className="hint">Import film to calibrate the camera.</p> : null}
      <p className="hint">
        {active
          ? `Using the calibration from ${active.start.toFixed(2)}s, version ${active.version}.`
          : 'No calibration covers this film time.'}
        {active && active.error
          ? ` Average error at ${active.checks?.length} check points: ${active.error.metres.toFixed(2)} m, ${active.error.pixels.toFixed(1)} px.`
          : active
            ? ' Alignment error is not measured.'
            : ''}
      </p>
      {lines ? (
        <div className="stack">
          <p className="hint">Pick two lines that cross the court. Click two points on each sideline, then two on each line. Near means nearer to the camera.</p>
          <div className="row">
            {([0, 1] as const).map((index) => (
              <label className="field" key={index}>{index === 0 ? 'First cross line' : 'Second cross line'}
                <select value={lines.cross[index]} onChange={(event) => control.setCrossLine(index, Number(event.target.value))}>
                  {CROSS_LINES.map((line) => <option key={line.y} value={line.y} disabled={line.y === lines.cross[1 - index]}>{line.name}</option>)}
                </select>
              </label>
            ))}
          </div>
          <p className="hint" role="status">{nextLineClick(lines) ?? 'The clicks do not make a court. Undo some of them and click again.'}</p>
          <div className="row">
            <button disabled={lines.clicks.length === 0} onClick={control.undoLineClick}>Undo last click</button>
            <button onClick={control.cancel}>Cancel</button>
          </div>
        </div>
      ) : marking ? (
        <div className="row">
          <span className="hint" role="status">Click the {control.nextCornerName} floor corner on the video.</span>
          <button onClick={control.cancel}>Cancel</button>
        </div>
      ) : (
        <div className="row">
          <button onClick={() => control.startMarking(false)} disabled={!canEdit || !set.videoId}>Mark four corners</button>
          <button onClick={() => control.startLines(false)} disabled={!canEdit || !set.videoId}>Mark court lines</button>
          <button onClick={() => control.startMarking(true)} disabled={!canEdit || !active}>Start a new calibration here</button>
          <button onClick={() => control.startLines(true)} disabled={!canEdit || !active}>Start a new calibration here from lines</button>
        </div>
      )}
      {active ? (
        <>
          <label className="row">
            <input type="checkbox" checked={control.showLines} onChange={(event) => control.setShowLines(event.target.checked)} />
            Show court lines
          </label>
          {!active.corners ? (
            <div className="stack">
              <p className="hint">A near corner of this court is behind the camera or far outside the picture. You cannot drag corners. Mark the court lines again to change them.</p>
              <div className="row">{markAgain}</div>
            </div>
          ) : draft ? (
            <div className="stack">
              <div className="row">
                <button className="primary" onClick={control.saveDraft}>Save corners</button>
                <button onClick={() => control.setDraft(null)}>Cancel adjustment</button>
                <span className="hint">Drag a corner, or focus it and use the arrow keys. Shift moves 10 pixels.</span>
              </div>
              {offScreen > 0 ? (
                <div className="row">
                  <span className="hint">{offScreen} of 4 corners are outside the picture. You cannot drag them.</span>
                  {markAgain}
                </div>
              ) : null}
            </div>
          ) : (
            <button onClick={() => control.setDraft(active.corners!)} disabled={!canEdit}>Adjust corners</button>
          )}
          <label className="field">Add a check point
            <select
              aria-label="Add a check point"
              value={mode?.kind === 'check' ? mode.index : ''}
              disabled={!canEdit}
              onChange={(event) => control.pickCheck(event.target.value === '' ? null : Number(event.target.value))}
            >
              <option value="">Choose a line intersection</option>
              {INTERSECTIONS.map((item, index) => <option key={item.name} value={index}>{item.name}</option>)}
            </select>
          </label>
          {mode?.kind === 'check' ? <p className="hint" role="status">Click {INTERSECTIONS[mode.index]?.name.toLowerCase()} on the video.</p> : null}
          {(active.checks ?? []).map((check) => {
            const error = checkError(active, check)
            const name = INTERSECTIONS.find((item) => item.court.x === check.court.x && item.court.y === check.court.y)?.name
            return (
              <p className="hint" key={`${check.court.x}-${check.court.y}`}>
                {name ?? `${check.court.x}, ${check.court.y}`}: {error.metres === null ? 'unavailable' : `${error.metres.toFixed(2)} m`}, {error.pixels.toFixed(1)} px
              </p>
            )
          })}
        </>
      ) : null}
      {calibrations.some((item) => item.earlierFilm) ? (
        <div className="stack">
          <p className="hint">Some calibrations were made for the earlier film. The app does not use them. If this is the same film, confirm them.</p>
          <button disabled={!canEdit || !set.videoId} onClick={control.confirmEarlier}>Use earlier calibrations for this film</button>
        </div>
      ) : null}
      {calibrations.map((item) => (
        <div className="row" key={item.id}>
          <span className="hint">From {item.start.toFixed(2)}s, version {item.version}{item.earlierFilm ? ', made for the earlier film' : ''}</span>
          <button aria-label={`Remove calibration from ${item.start.toFixed(2)}s`} disabled={!canEdit} onClick={() => onChange(removeCalibration(set, item.id))}>Remove</button>
        </div>
      ))}

      {rally && contact ? (
        <div className="stack">
          <strong>Place this contact from the video</strong>
          {(['origin', 'end'] as const).map((endpoint) => {
            const follows = endpoint === 'end' && endFollowsNext(contact, rally.contacts)
            return (
              <div className="stack" key={endpoint}>
                <p className="hint">{endpoint === 'origin' ? 'Origin' : 'End'}: {follows ? 'follows the next contact' : describe(contact, endpoint)}</p>
                <div className="row">
                  <button aria-pressed={mode?.kind === 'place' && mode.endpoint === endpoint} disabled={!canEdit || !active} onClick={() => control.togglePlace(endpoint)}>
                    Click {endpoint} on video
                  </button>
                  <button disabled={!canEdit || follows || !contact[endpoint]} onClick={() => onChange(updateContact(set, rally.id, contact.id, unknownPatch(endpoint)))}>
                    Mark {endpoint} unknown
                  </button>
                </div>
              </div>
            )
          })}
          {mode?.kind === 'place' ? (
            <label className="field">Point type
              <select aria-label="Point type" value={mode.pointType} onChange={(event) => control.setPointType(event.target.value as PointType)}>
                {pointTypes(contact.skill, mode.endpoint).map((type) => <option key={type} value={type}>{TYPE_LABELS[type]}</option>)}
              </select>
            </label>
          ) : null}
          {mode?.kind === 'place' && mode.pointType === 'takeoff' ? (
            <p className="hint">Click where the player left the floor. The point is saved as an estimate.</p>
          ) : null}
        </div>
      ) : null}

      {stale.length > 0 ? (
        <div className="stack" aria-label="Points that need review">
          <strong>Needs review ({stale.length})</strong>
          <p className="hint">The calibration changed after these points were placed. They have not moved.</p>
          {stale.map((item) => {
            const label = `${item.source.time.toFixed(2)}s ${item.contact.skill} ${item.endpoint}`
            return (
              <div className="row" key={`${item.contact.id}-${item.endpoint}`}>
                <button onClick={() => onOpen(item.rallyId, item.contact.id, item.source.time)}>Open {label}</button>
                <button
                  disabled={!canEdit}
                  onClick={() => {
                    const next = recompute(set, item)
                    if (next) onChange(next)
                  }}
                >
                  Recompute from the saved pixel
                </button>
                <button disabled={!canEdit} onClick={() => onChange(keep(set, item))}>Keep</button>
              </div>
            )
          })}
        </div>
      ) : null}
    </section>
  )
}
