import { useCallback, useEffect, useRef, useState, type MouseEvent } from 'react'
import { videoUrl } from '../api.ts'
import {
  clock, countSummary, DIAGRAM, DIAGRAM_BOX, DOT_NOTES, dotAt, fromDiagramClick, needsCheck, sampleAt,
  shortName, SOURCE_LABELS, STATUS_LABELS, toDiagram,
} from '../domain/positions.ts'
import { playerLabel } from '../domain/project.ts'
import { cancelJob, errorText } from '../exports.ts'
import {
  getPositions, getPositionsJob, getRallyPositions, removeEntry, saveEntry, startPositionsJob,
  type PositionsJob, type RallyPositions, type TrackedPlayer,
} from '../positions.ts'
import type { MatchSet, Point, Project } from '../schema.ts'
import './PositionsPanel.css'

const POLL_MS = 1000
const NOT_A_PLAYER = 'none'
const CLEAR = 'clear'

type Props = { project: Project; currentSet: MatchSet; dirty: boolean }

export function PositionsPanel({ project, currentSet, dirty }: Props) {
  const [rallies, setRallies] = useState<RallyPositions[] | null>(null)
  const [job, setJob] = useState<PositionsJob | null>(null)
  const [chosen, setChosen] = useState('')
  const [detail, setDetail] = useState<RallyPositions | null>(null)
  const [time, setTime] = useState(0)
  const [size, setSize] = useState<{ width: number; height: number } | null>(null)
  const [placing, setPlacing] = useState<string | null>(null)
  const [left, setLeft] = useState('')
  const [back, setBack] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [note, setNote] = useState('')
  const [tick, setTick] = useState(0)
  const video = useRef<HTMLVideoElement | null>(null)
  const frame = useRef(0)

  const reload = useCallback(() => setTick((value) => value + 1), [])
  const working = job?.status === 'queued' || job?.status === 'running'

  useEffect(() => {
    let current = true
    let timer: number | undefined
    const poll = async () => {
      try {
        const next = await getPositionsJob(currentSet.id)
        if (!current) return
        setJob(next)
        if (next?.status === 'queued' || next?.status === 'running') timer = window.setTimeout(poll, POLL_MS)
      } catch (caught) {
        if (current) setError(errorText(caught, 'Player tracking needs the local server.'))
      }
    }
    void poll()
    return () => {
      current = false
      window.clearTimeout(timer)
    }
  }, [currentSet.id, tick])

  useEffect(() => {
    let current = true
    getPositions(currentSet.id)
      .then((next) => { if (current) setRallies(next) })
      .catch((caught: unknown) => { if (current) setError(errorText(caught, 'Could not load player positions.')) })
    return () => { current = false }
  }, [currentSet.id, project.revision, tick, working])

  const rally = rallies?.find((item) => item.rallyId === chosen) ?? rallies?.find((item) => item.players.length) ?? rallies?.[0]
  const rallyId = rally?.rallyId

  useEffect(() => {
    if (!rallyId) return
    let current = true
    getRallyPositions(currentSet.id, rallyId)
      .then((next) => { if (current) setDetail(next) })
      .catch((caught: unknown) => { if (current) setError(errorText(caught, 'Could not load that rally.')) })
    return () => { current = false }
  }, [currentSet.id, rallyId, rallies])

  const serve = rally?.serve
  const seek = useCallback((seconds: number) => {
    setTime(seconds)
    if (video.current) video.current.currentTime = seconds
  }, [])
  useEffect(() => {
    video.current?.pause()
    if (serve !== undefined) seek(serve)
  }, [rallyId, serve, seek])

  useEffect(() => () => cancelAnimationFrame(frame.current), [])

  /** Follows the film every frame while it plays, and stops at the end of the rally. */
  function follow() {
    const film = video.current
    if (!film) return
    setTime(film.currentTime)
    if (rally && !film.paused && film.currentTime >= rally.end) film.pause()
    cancelAnimationFrame(frame.current)
    if (!film.paused) frame.current = requestAnimationFrame(follow)
  }

  async function act(action: () => Promise<void>, done = '') {
    setBusy(true)
    setError('')
    setNote('')
    try {
      await action()
      setNote(done)
    } catch (caught) {
      setError(errorText(caught, 'That did not work. Check that the local server is running.'))
    } finally {
      setBusy(false)
      reload()
    }
  }

  const shown = detail && detail.rallyId === rallyId ? detail : rally
  const name = (playerId: string) => playerLabel(project, shown?.team ?? 'home', playerId)
  const short = (playerId: string) => shortName(playerId, project[shown?.team ?? 'home'].players, name(playerId))

  function choose(value: string, person: { anchor: TrackedPlayer['anchor']; entryIds: string[] }) {
    if (!shown || !value) return
    if (value === CLEAR) {
      void act(async () => { for (const id of person.entryIds) await removeEntry(id) }, 'Entry cleared.')
    } else if (person.anchor) {
      const anchor = person.anchor
      void act(() => saveEntry({
        setId: currentSet.id, rallyId: shown.rallyId, kind: 'name', ...anchor,
        playerId: value === NOT_A_PLAYER ? null : value,
      }), 'Name saved.')
    }
  }

  function place(playerId: string, at: Point) {
    if (!shown) return
    void act(async () => {
      await saveEntry({ setId: currentSet.id, rallyId: shown.rallyId, kind: 'spot', playerId, ...at })
      setPlacing(null)
      setLeft('')
      setBack('')
    }, 'Place saved.')
  }

  function clickCourt(event: MouseEvent<SVGSVGElement>) {
    const at = fromDiagramClick(event, event.currentTarget.getBoundingClientRect())
    if (placing && at && !busy) place(placing, at)
  }

  function whoSelect(label: string, person: { anchor: TrackedPlayer['anchor']; entryIds: string[] }) {
    return (
      <select aria-label={label} value="" disabled={busy} onChange={(event) => choose(event.target.value, person)}>
        <option value="">Correct who this is</option>
        {shown?.players.map((item) => <option key={item.playerId} value={item.playerId}>{name(item.playerId)}</option>)}
        <option value={NOT_A_PLAYER}>Not a player</option>
        {person.entryIds.length ? <option value={CLEAR}>Clear my entry</option> : null}
      </select>
    )
  }

  const boxes = [
    ...(shown?.players ?? []).map((item) => ({ key: item.playerId, label: short(item.playerId), path: item.path ?? [] })),
    ...(shown?.others ?? []).map((item, index) => ({
      key: `other-${item.trackId}`, label: item.notPlayer ? 'Not a player' : `Person ${index + 1}`, path: item.path ?? [],
    })),
  ].flatMap((item) => {
    const sample = sampleAt(item.path, time)
    return sample ? [{ ...item, sample }] : []
  })
  const tracked = shown && shown.players.length > 0

  return (
    <section className="positions-panel stack" aria-labelledby="positions-heading">
      <h2 id="positions-heading">Player positions</h2>
      <p className="hint">Set: {currentSet.name}. Follows the team on the camera's side of the net in each rally.</p>
      <div className="row">
        <button type="button" className="primary" disabled={busy || working || dirty || !currentSet.videoId}
          onClick={() => void act(() => startPositionsJob(currentSet.id))}>
          Track players in this set
        </button>
        {working && job ? <>
          <progress max={1} value={job.progress} aria-label="Player tracking progress" />
          <span>{job.cancelRequested ? 'Cancelling' : job.status === 'queued' ? 'Waiting' : `${Math.round(job.progress * 100)}%`}</span>
          <button type="button" disabled={job.cancelRequested} onClick={() => void act(() => cancelJob(job.id))}>Cancel tracking</button>
        </> : null}
      </div>
      {!currentSet.videoId ? <p className="hint">This set has no video. Import or relink film first.</p> : null}
      {dirty ? <p className="hint">Waiting for your edits to save.</p> : null}
      {job?.status === 'failed' ? <p className="banner error" role="alert">{job.error}</p> : null}
      {job?.status === 'cancelled' ? <p role="status">Tracking was cancelled. Finished rallies are kept.</p> : null}
      {error ? <p className="banner error" role="alert">{error}</p> : null}
      {note ? <p className="hint" role="status">{note}</p> : null}
      {rallies ? <p role="status">{countSummary(rallies)}</p> : null}
      {rallies?.length && rally ? (
        <label className="field">Rally
          <select value={rally.rallyId} onChange={(event) => { setChosen(event.target.value); setPlacing(null) }}>
            {rallies.map((item) => (
              <option key={item.rallyId} value={item.rallyId}>
                Rally {item.number} at {clock(item.start)}, {STATUS_LABELS[item.status]}
              </option>
            ))}
          </select>
        </label>
      ) : null}
      {shown?.reason ? <p>{shown.reason}</p> : null}
      {shown?.status === 'outOfDate' ? <p>The rally or the calibration changed after tracking. Track players again.</p> : null}
      {tracked && currentSet.videoId ? <>
        <div className="positions-views">
          <div className="positions-film">
            <video ref={video} src={videoUrl(currentSet.videoId)} controls playsInline preload="auto" aria-label="Rally film"
              onLoadedMetadata={(event) => {
                setSize({ width: event.currentTarget.videoWidth, height: event.currentTarget.videoHeight })
                event.currentTarget.currentTime = shown.serve
              }}
              onPlay={follow} onPause={follow} onSeeked={follow} onTimeUpdate={follow} />
            {size && size.width > 0 ? (
              <svg viewBox={`0 0 ${size.width} ${size.height}`} preserveAspectRatio="xMidYMid meet" aria-hidden="true">
                {boxes.map(({ key, label, sample }) => (
                  <g key={key}>
                    <rect x={sample[3]} y={sample[4]} width={sample[5] - sample[3]} height={sample[6] - sample[4]} strokeWidth={size.width / 400} />
                    <text x={(sample[3] + sample[5]) / 2} y={sample[4] - size.width / 150} fontSize={size.width / 45}>{label}</text>
                  </g>
                ))}
              </svg>
            ) : null}
          </div>
          <svg className={placing ? 'positions-court placing' : 'positions-court'} viewBox={DIAGRAM_BOX} onClick={clickCourt}
            role="group" aria-label={`Court at ${clock(time)}. The net is at the top.`}>
            <rect className="floor" {...toDiagram({ x: 0, y: 9 })} width={9} height={9} />
            <line x1={toDiagram({ x: 0, y: 6 }).x} x2={toDiagram({ x: 9, y: 6 }).x} y1={toDiagram({ x: 0, y: 6 }).y} y2={toDiagram({ x: 9, y: 6 }).y} />
            <line className="net" x1={0} x2={DIAGRAM.right - DIAGRAM.left} y1={toDiagram({ x: 0, y: 9 }).y} y2={toDiagram({ x: 0, y: 9 }).y} />
            <text x={0.3} y={toDiagram({ x: 0, y: 9 }).y - 0.2}>Net</text>
            {shown.players.map((player) => {
              const dot = dotAt(player, time)
              const at = toDiagram(dot)
              return (
                <g key={player.playerId} className={`dot ${dot.kind}`} role="img"
                  aria-label={`Position ${player.position}, ${name(player.playerId)}${DOT_NOTES[dot.kind] ? `, ${DOT_NOTES[dot.kind]}` : ''}`}>
                  <circle cx={at.x} cy={at.y} r={0.45} />
                  <text className="position" x={at.x} y={at.y + 0.2}>{player.position}</text>
                  <text x={at.x} y={at.y + 1}>{short(player.playerId)}</text>
                  {DOT_NOTES[dot.kind].split(', ').map((words, index) => words
                    ? <text key={words} className="dot-note" x={at.x} y={at.y + 1.55 + index * 0.5}>{words}</text>
                    : null)}
                </g>
              )
            })}
          </svg>
        </div>
        <p className="hint">A name you enter also helps the app recognize that player in the other rallies.</p>
        <ul className="positions-list" aria-label="The six players">
          {shown.players.map((player) => (
            <li key={player.playerId}>
              <span>Position {player.position}</span>
              <strong>{name(player.playerId)}</strong>
              <span>{SOURCE_LABELS[player.source]}</span>
              {needsCheck(player) ? <span className="check">Check this</span> : null}
              {player.anchor ? whoSelect(`Who is at position ${player.position}, ${name(player.playerId)}`, player) : null}
              {!player.seenAtServe ? (
                <button type="button" disabled={busy} aria-pressed={placing === player.playerId}
                  aria-label={`Place ${name(player.playerId)} on the court`}
                  onClick={() => setPlacing(placing === player.playerId ? null : player.playerId)}>
                  Place on the court
                </button>
              ) : null}
              {!player.anchor && player.entryIds.length ? (
                <button type="button" disabled={busy} aria-label={`Clear my entry for ${name(player.playerId)}`}
                  onClick={() => choose(CLEAR, player)}>Clear my entry</button>
              ) : null}
              {placing === player.playerId ? (
                <form className="row positions-place" onSubmit={(event) => {
                  event.preventDefault()
                  // The near team's left sideline is x = 0 and the net is y = 9.
                  place(player.playerId, { x: Number(left), y: 9 - Number(back) })
                }}>
                  <span role="status">Click the court where {name(player.playerId)} stood at the serve, or type the distances.</span>
                  <label className="field">Metres from the left sideline
                    <input type="number" required min={-3} max={12} step={0.1} value={left} onChange={(event) => setLeft(event.target.value)} />
                  </label>
                  <label className="field">Metres back from the net
                    <input type="number" required min={0} max={14} step={0.1} value={back} onChange={(event) => setBack(event.target.value)} />
                  </label>
                  <button type="submit" disabled={busy}>Save place</button>
                </form>
              ) : null}
            </li>
          ))}
        </ul>
        {shown.others.length ? <>
          <h3>Other tracked people</h3>
          <ul className="positions-list" aria-label="Other tracked people">
            {shown.others.map((person, index) => (
              <li key={person.trackId}>
                <strong>{person.notPlayer ? 'Not a player' : `Person ${index + 1}`}</strong>
                <span>{person.notPlayer ? 'Entered by you' : 'No name yet'}</span>
                <button type="button" aria-label={`Show person ${index + 1} at ${clock(person.anchor.time)}`}
                  onClick={() => seek(person.anchor.time)}>Show on film</button>
                {whoSelect(`Who is person ${index + 1}`, person)}
              </li>
            ))}
          </ul>
        </> : null}
      </> : null}
    </section>
  )
}
