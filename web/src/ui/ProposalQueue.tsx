import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import { ApiError, getProject, videoUrl } from '../api.ts'
import { courtSix, loopWindow, rallyForTime } from '../domain/proposals.ts'
import { playerLabel, teamOf } from '../domain/project.ts'
import { decideProposal, getMetrics, listProposals, saveProposals, undoDecision, type ContactValue, type Metrics, type Proposal } from '../proposals.ts'
import type { MatchSet, Project, Side, Skill } from '../schema.ts'

type Props = {
  project: Project
  currentSet: MatchSet
  dirty: boolean
  /** The observations behind the evaluation on screen, or null. */
  observations: string | null
  onProject: (project: Project) => void
}

const SKILLS: Skill[] = ['serve', 'reception', 'set', 'attack', 'block', 'dig']
const SIDES: Side[] = ['home', 'away']

export function ProposalQueue({ project, currentSet, dirty, observations, onProject }: Props) {
  const [items, setItems] = useState<Proposal[]>([])
  const [lastDecision, setLastDecision] = useState<string | null>(null)
  const [metrics, setMetrics] = useState<Metrics | null>(null)
  const [drafts, setDrafts] = useState<Record<string, Partial<ContactValue>>>({})
  const [side, setSide] = useState<Side>('home')
  const [camera, setCamera] = useState('')
  const [offset, setOffset] = useState('0')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [reload, setReload] = useState(0)
  const [loop, setLoop] = useState<{ id: string; start: number; end: number } | null>(null)
  const video = useRef<HTMLVideoElement | null>(null)
  const started = useRef<Record<string, number>>({})
  const list = useRef<HTMLDivElement | null>(null)
  const heading = useRef<HTMLHeadingElement | null>(null)
  const focusAt = useRef<number | null>(null)

  // A decided card leaves the list. Keep the keyboard on the card that takes its place.
  useEffect(() => {
    const index = focusAt.current
    if (index === null || busy) return
    const cards = list.current?.querySelectorAll<HTMLElement>('[data-proposal]') ?? []
    if ([...cards].some((card) => card.dataset.proposal === decided.current)) return
    focusAt.current = null
    const next = cards[Math.min(index, cards.length - 1)] ?? heading.current
    next?.focus()
  }, [items, busy])
  const decided = useRef('')

  useEffect(() => {
    let current = true
    Promise.all([listProposals(currentSet.id), getMetrics()])
      .then(([queue, results]) => {
        if (!current) return
        setItems(queue.proposals)
        setLastDecision(queue.lastDecisionId)
        setMetrics(results)
      })
      .catch(() => { if (current) setError('Could not load saved suggestions.') })
    return () => { current = false }
  }, [currentSet.id, project.revision, reload])

  useEffect(() => {
    const element = video.current
    if (!element || !loop) return
    element.currentTime = loop.start
    void element.play()?.catch(() => setError('Press play on the film to start the clip.'))
  }, [loop])

  function touch(id: string) {
    started.current[id] ??= Date.now()
  }

  async function act(action: () => Promise<void>) {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await action()
    } catch (cause) {
      const body = cause instanceof ApiError ? cause.body as { detail?: unknown } | null : null
      if (body?.detail === 'stale revision') {
        try {
          onProject(await getProject())
          setError('The match changed since this page loaded. The latest copy is loaded now. Decide again.')
        } catch {
          setError('The match changed since this page loaded. Reload the page and decide again.')
        }
      } else {
        setError(typeof body?.detail === 'string' ? body.detail : 'The server did not save that. Try again.')
      }
    } finally {
      setBusy(false)
      setReload((value) => value + 1)
    }
  }

  function save() {
    void act(async () => {
      let fixture: unknown
      try {
        fixture = JSON.parse(observations ?? '')
      } catch {
        setError('The observation file is not valid JSON.')
        return
      }
      const result = await saveProposals({ setId: currentSet.id, fixture, side, camera, offset: Number(offset) })
      setMessage(`Saved ${result.saved} new suggestions. ${result.alreadySaved + result.alreadyDecided} were already saved or decided.`)
    })
  }

  function valueOf(item: Proposal): ContactValue {
    return { ...item.proposed, ...drafts[item.id] }
  }

  function decide(item: Proposal, decision: 'accept' | 'reject') {
    const value = valueOf(item)
    const rally = rallyForTime(currentSet, value.time)
    if (busy || dirty || (decision === 'accept' && (!value.team || !rally))) return
    const since = started.current[item.id]
    const seconds = since ? (Date.now() - since) / 1000 : undefined
    const index = open.findIndex((entry) => entry.id === item.id)
    void act(async () => {
      const saved = await decideProposal(item.id, {
        decision,
        revision: project.revision,
        seconds: seconds !== undefined && seconds < 600 ? seconds : undefined,
        ...(decision === 'accept' ? { ...value, reopenRally: rally?.confirmed === true } : {}),
      })
      delete started.current[item.id]
      decided.current = item.id
      focusAt.current = index
      if (saved) onProject(saved)
      setMessage(decision === 'accept' ? 'Contact added. Set its outcome in Review, then confirm the point.' : 'Suggestion rejected. The match did not change.')
    })
  }

  function undo() {
    if (busy || dirty || !lastDecision) return
    void act(async () => {
      const saved = await undoDecision(currentSet.id, project.revision)
      if (saved) onProject(saved)
      setMessage('Undid the last decision.')
    })
  }

  function onKeyDown(event: KeyboardEvent<HTMLElement>) {
    const target = event.target as HTMLElement
    if (event.ctrlKey || event.metaKey || event.altKey || target.matches('input, select, textarea')) return
    const key = event.key.toLowerCase()
    if (key === 'u') {
      event.preventDefault()
      undo()
      return
    }
    const card = target.closest<HTMLElement>('[data-proposal]')
    const item = open.find((entry) => entry.id === card?.dataset.proposal)
    if (!card || !item) return
    if (key === 'a') decide(item, 'accept')
    else if (key === 'r') decide(item, 'reject')
    else if (key === 'l') play(item)
    else if (key === 'j' || key === 'k') {
      const cards = [...(list.current?.querySelectorAll<HTMLElement>('[data-proposal]') ?? [])]
      cards[cards.indexOf(card) + (key === 'j' ? 1 : -1)]?.focus()
    } else return
    event.preventDefault()
  }

  function play(item: Proposal) {
    touch(item.id)
    setLoop({ id: item.id, ...loopWindow(valueOf(item).time, currentSet.duration) })
  }

  const open = items.filter((item) => item.status === 'open')

  return <section className="proposal-queue stack" aria-labelledby="proposal-heading" onKeyDown={onKeyDown}>
    <h2 id="proposal-heading" ref={heading} tabIndex={-1}>Suggestion review</h2>
    <p className="hint">Saved suggestions do not change the match. Accepting one adds a contact with no outcome, so it earns no kill, ace or assist. Keys on a suggestion: A accept, R reject, L loop, J next, K previous, U undo.</p>
    {observations ? <div className="row">
      <label className="field">Team in these observations
        <select value={side} onChange={(event) => setSide(event.target.value as Side)}>
          {SIDES.map((value) => <option key={value} value={value}>{teamOf(project, value).name}</option>)}
        </select>
      </label>
      <label className="field">Camera label<input value={camera} maxLength={60} placeholder="end line" onChange={(event) => setCamera(event.target.value)} /></label>
      <label className="field">Clip start in set film (seconds)<input type="number" min="0" step="0.1" value={offset} onChange={(event) => setOffset(event.target.value)} /></label>
      <button type="button" disabled={busy} onClick={save}>Save suggestions for review</button>
    </div> : <p className="hint">Evaluate observations to save new suggestions for {currentSet.name}.</p>}
    {dirty ? <p className="banner" role="status">Wait for your edits to save before deciding.</p> : null}
    {error ? <p className="banner error" role="alert">{error}</p> : null}
    {message ? <p role="status">{message}</p> : null}
    {currentSet.videoId
      ? <video ref={video} className="proposal-film" aria-label="Suggestion film" src={videoUrl(currentSet.videoId)} controls muted playsInline
          onTimeUpdate={(event) => { if (loop && event.currentTarget.currentTime >= loop.end) event.currentTarget.currentTime = loop.start }} />
      : <p className="hint">This set has no film, so clips are unavailable.</p>}
    <div className="row">
      <strong>{open.length} open</strong>
      <button type="button" disabled={busy || dirty || !lastDecision} onClick={undo}>Undo last decision</button>
    </div>
    <div ref={list} className="stack">
      {open.map((item) => {
        const value = valueOf(item)
        const rally = rallyForTime(currentSet, value.time)
        const six = courtSix(currentSet, rally?.id ?? null)
        const number = rally ? currentSet.rallies.indexOf(rally) + 1 : 0
        const change = (patch: Partial<ContactValue>) => {
          touch(item.id)
          setDrafts((all) => ({ ...all, [item.id]: { ...all[item.id], ...patch } }))
        }
        const choose = (encoded: string) => {
          const [team, playerId] = encoded.split(':')
          change({ team: team as Side, playerId: playerId || null })
        }
        const name = `${item.proposed.skill} at ${item.proposed.time.toFixed(2)} seconds`
        const missingPlayer = value.team && value.playerId && !six[value.team].includes(value.playerId)
        return <article key={item.id} data-proposal={item.id} className="proposal-card" tabIndex={0} aria-label={`Suggested ${name}`} onFocus={() => touch(item.id)}>
          <strong>{item.proposed.skill} · {item.proposed.time.toFixed(2)}s · {item.proposed.team ? playerLabel(project, item.proposed.team, item.proposed.playerId) : 'team unknown'} · confidence {(item.confidence * 100).toFixed(0)}% · {rally ? `rally ${number}` : 'no rally'}</strong>
          {item.disagreements.map((entry) => <p key={entry.kind} className="banner">{entry.text}</p>)}
          {!rally ? <p className="banner">{item.note ?? 'This time falls in no rally.'}</p> : null}
          {rally?.confirmed ? <p className="hint">Rally {number} is confirmed. Accepting returns it to unconfirmed. Its point and contacts leave the totals until you confirm it again.</p> : null}
          <div className="row">
            <label className="field">Player
              <select value={value.team ? `${value.team}:${value.playerId ?? ''}` : ''} onChange={(event) => choose(event.target.value)}>
                {value.team ? null : <option value="">Choose a team and player</option>}
                {missingPlayer ? <option value={`${value.team}:${value.playerId}`}>{playerLabel(project, value.team!, value.playerId)} (not on court)</option> : null}
                {SIDES.map((team) => {
                  const opponent = item.proposed.team !== null && team !== item.proposed.team
                  return <optgroup key={team} label={`${opponent ? 'Opponent: ' : ''}${teamOf(project, team).name}`}>
                    {six[team].map((id) => <option key={id} value={`${team}:${id}`}>{playerLabel(project, team, id)}</option>)}
                    <option value={`${team}:`}>{opponent ? 'Opponent' : teamOf(project, team).name}, unknown player</option>
                  </optgroup>
                })}
              </select>
            </label>
            <label className="field">Skill
              <select value={value.skill} onChange={(event) => change({ skill: event.target.value as Skill })}>
                {SKILLS.map((skill) => <option key={skill} value={skill}>{skill}</option>)}
              </select>
            </label>
            <label className="field">Time (seconds)<input type="number" min="0" step="0.05" value={value.time} onChange={(event) => change({ time: Number(event.target.value) })} /></label>
          </div>
          <div className="row">
            <button type="button" aria-pressed={loop?.id === item.id} disabled={!currentSet.videoId} onClick={() => play(item)}>Loop clip</button>
            <button type="button" className="primary" disabled={busy || dirty || !rally || !value.team} onClick={() => decide(item, 'accept')}>{rally?.confirmed ? 'Accept and reopen rally' : 'Accept'}</button>
            <button type="button" disabled={busy || dirty} onClick={() => decide(item, 'reject')}>Reject</button>
          </div>
        </article>
      })}
    </div>
    {items.some((item) => item.contactMissing) ? <p className="hint">A contact from an accepted suggestion is no longer in the match. A restore or an earlier revision removed it.</p> : null}
    <h3>Reviewed suggestion results</h3>
    {metrics?.rows.length ? <>
      <p className="hint">Precision is the share of decided suggestions accepted unchanged. The target is {(metrics.target * 100).toFixed(0)}%. A verdict needs {metrics.minimumReviewed} decisions. Missed counts tagged contacts that no suggestion covered in the observed time. A rejected suggestion covers nothing.</p>
      <div className="tracking-table-wrap"><table><thead><tr><th>Camera</th><th>Skill</th><th>Offered</th><th>Unchanged</th><th>Edited</th><th>Rejected</th><th>Precision</th><th>Missed</th><th>Median seconds</th><th>Verdict</th></tr></thead><tbody>
        {metrics.rows.map((row) => <tr key={`${row.camera}-${row.skill}`}>
          <td>{row.camera}</td><th scope="row">{row.skill}</th><td>{row.offered}</td><td>{row.accepted}</td><td>{row.edited}</td><td>{row.rejected}</td>
          <td>{row.precision == null ? 'Unavailable' : `${(row.precision * 100).toFixed(1)}%`}</td><td>{row.missed}</td>
          <td>{row.medianSeconds == null ? 'Unavailable' : row.medianSeconds.toFixed(1)}</td><td>{row.verdict}</td>
        </tr>)}
      </tbody></table></div>
    </> : <p className="hint">No suggestions have been saved yet.</p>}
  </section>
}
