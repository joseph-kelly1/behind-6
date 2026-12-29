import { useEffect, useState } from 'react'
import { evaluateTracking, getTrackingFixtures, getTrackingSettings, saveTrackingSettings, type TrackingResponse, type TrackingSwitches } from '../tracking.ts'
import type { MatchSet, Project, Session } from '../schema.ts'
import { ProposalQueue } from './ProposalQueue.tsx'
import './TrackingPanel.css'

type Props = { session: Session; project: Project; currentSet: MatchSet; dirty: boolean; onProject?: (project: Project) => void }

const OFF: TrackingSwitches = { playerTracking: false, jerseyReading: false, skillSuggestions: false }
const SKILLS = ['attack', 'serve', 'reception', 'set', 'dig', 'block']

function playerLabel(fixtureText: string, playerId: string): string {
  try {
    const fixture: unknown = JSON.parse(fixtureText)
    if (fixture && typeof fixture === 'object' && 'players' in fixture && Array.isArray(fixture.players)) {
      const player = fixture.players.find((item: unknown) => item && typeof item === 'object' && 'id' in item && item.id === playerId)
      if (player && typeof player === 'object' && 'name' in player && typeof player.name === 'string' && player.name.trim()) {
        return player.name
      }
    }
  } catch {
    return playerId
  }
  return playerId
}

export function TrackingPanel({ session, project, currentSet, dirty, onProject }: Props) {
  const [switches, setSwitches] = useState<TrackingSwitches>(OFF)
  const [fixtureText, setFixtureText] = useState('')
  const [result, setResult] = useState<TrackingResponse | null>(null)
  const [loading, setLoading] = useState(true)
  const [running, setRunning] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const canAdmin = session.mode === 'local' || session.user?.role === 'admin'

  useEffect(() => {
    let current = true
    getTrackingSettings().then((value) => { if (current) setSwitches(value) })
      .catch(() => { if (current) setError('Could not load tracking settings.') })
      .finally(() => { if (current) setLoading(false) })
    return () => { current = false }
  }, [])

  async function changeSwitch(key: keyof TrackingSwitches, value: boolean) {
    const next = { ...switches, [key]: value }
    setSwitches(next)
    setResult(null)
    setSaving(true)
    setError('')
    try {
      setSwitches(await saveTrackingSettings(next))
      setStatus('Tracking settings saved.')
    } catch {
      setSwitches(switches)
      setError('Could not save tracking settings. An administrator can change these switches.')
    } finally {
      setSaving(false)
    }
  }

  async function loadExample() {
    setError('')
    try {
      const examples = await getTrackingFixtures()
      const selected = examples[0]
      setFixtureText(JSON.stringify(selected, null, 2))
      setResult(null)
      setStatus('Loaded an invented example. It does not contain match film.')
    } catch {
      setError('Could not load the fictional fixture.')
    }
  }

  async function importFile(file?: File) {
    if (!file) return
    try {
      setFixtureText(await file.text())
      setResult(null)
      setError('')
      setStatus(`Loaded ${file.name}. Review the observation data before running it.`)
    } catch {
      setError('Could not read that JSON file.')
    }
  }

  async function run() {
    setRunning(true)
    setError('')
    try {
      const body: unknown = JSON.parse(fixtureText)
      setResult(await evaluateTracking(body))
      setStatus('Evaluation finished. Suggestions remain provisional.')
    } catch (cause) {
      setError(cause instanceof SyntaxError ? 'The observation file is not valid JSON.' : 'Evaluation failed. Check the observation schema and enabled switches.')
      setResult(null)
    } finally {
      setRunning(false)
    }
  }

  return <section className="tracking-panel stack" aria-labelledby="tracking-heading">
    <h2 id="tracking-heading">Local tracking experiment</h2>
    <p className="hint">Set: {currentSet.name}. {project.name} observations stay in this local app. {dirty ? 'The current project has unsaved changes.' : ''}</p>
    <p>Import observation JSON from this set. The experiment does not read video pixels or change scoring records. Suggestions stay provisional.</p>
    {loading ? <p role="status">Loading tracking settings…</p> : <fieldset className="tracking-switches">
      <legend>Local analysis switches</legend>
      {([['playerTracking', 'Player tracking'], ['jerseyReading', 'Jersey reading'], ['skillSuggestions', 'Skill suggestions']] as const).map(([key, label]) =>
        <label key={key}><input type="checkbox" checked={switches[key]} disabled={!canAdmin || saving} onChange={(event) => void changeSwitch(key, event.target.checked)} />{label}</label>)}
      {!canAdmin ? <p className="hint">Ask a club administrator to change these switches.</p> : null}
      {switches.skillSuggestions && !switches.playerTracking ? <p role="status">Player tracking is off. Skill suggestions are unavailable.</p> : null}
    </fieldset>}
    <div className="row">
      <label className="field">Observation JSON file<input aria-label="Observation JSON file" type="file" accept=".json,application/json" disabled={saving} onChange={(event) => void importFile(event.target.files?.[0])} /></label>
      <button type="button" disabled={saving} onClick={() => void loadExample()}>Load fictional example</button>
    </div>
    <details className="tracking-input">
      <summary>Observation JSON input</summary>
      <label className="field">Observation data<textarea aria-label="Observation data" rows={12} disabled={saving} value={fixtureText} onChange={(event) => { setFixtureText(event.target.value); setResult(null) }} spellCheck={false} /></label>
    </details>
      <button type="button" className="primary" onClick={() => void run()} disabled={running || saving || loading || !fixtureText.trim() || !switches.playerTracking || !Object.values(switches).some(Boolean)}>
      {running ? 'Evaluating…' : 'Evaluate observations'}
    </button>
    {error ? <p className="banner error" role="alert">{error}</p> : null}
    {status ? <p role="status">{status}</p> : null}
    {result ? <>
      {result.notices?.map((notice) => <p className="banner" role="status" key={notice}>{notice}</p>)}
      <h3>Tracks</h3>
      <div className="tracking-table-wrap"><table><thead><tr><th>Track</th><th>Frames</th><th>Jersey</th><th>Player</th><th>Jersey evidence</th></tr></thead><tbody>
        {result.tracks.map((track) => <tr key={track.id}><td>{track.id}</td><td>{track.frames.length}</td><td>{track.jersey ?? 'Unknown'}</td><td>{track.playerId ? playerLabel(fixtureText, track.playerId) : 'Unknown'}</td><td>{Object.entries(track.jerseyEvidence).map(([jersey, confidence]) => `${jersey}: ${confidence.toFixed(2)}`).join(', ') || 'None'}</td></tr>)}
        {result.tracks.length === 0 ? <tr><td colSpan={5}>No tracks available.</td></tr> : null}
      </tbody></table></div>
      <h3>Player identity evaluation</h3>
      <p>{result.identityEvaluation.labeledTracks} labeled tracks. {result.identityEvaluation.misses} misses. Empty denominators show unavailable.</p>
      <div className="tracking-table-wrap"><table><thead><tr><th>Labeled tracks</th><th>Identified</th><th>True positive</th><th>False positive</th><th>Precision</th><th>Coverage</th><th>Misses</th></tr></thead><tbody><tr>
        <td>{result.identityEvaluation.labeledTracks}</td><td>{result.identityEvaluation.identified}</td><td>{result.identityEvaluation.truePositive}</td><td>{result.identityEvaluation.falsePositive}</td>
        <td>{result.identityEvaluation.precision == null ? 'Unavailable' : `${(result.identityEvaluation.precision * 100).toFixed(1)}%`}</td>
        <td>{result.identityEvaluation.coverage == null ? 'Unavailable' : `${(result.identityEvaluation.coverage * 100).toFixed(1)}%`}</td><td>{result.identityEvaluation.misses}</td>
      </tr></tbody></table></div>
      <h3>Skill evaluation</h3>
      <div className="tracking-table-wrap"><table><thead><tr><th>Skill</th><th>Suggested</th><th>True positive</th><th>False positive</th><th>Precision</th><th>Coverage</th><th>Misses</th></tr></thead><tbody>
        {SKILLS.map((skill) => { const row = result.evaluation.perSkill[skill]; return <tr key={skill}><th scope="row">{skill}</th><td>{row?.suggested ?? 0}</td><td>{row?.truePositive ?? 0}</td><td>{row?.falsePositive ?? 0}</td><td>{row?.precision == null ? 'Unavailable' : `${(row.precision * 100).toFixed(1)}%`}</td><td>{row?.coverage == null ? 'Unavailable' : `${(row.coverage * 100).toFixed(1)}%`}</td><td>{row?.misses ?? 0}</td></tr>})}
      </tbody></table></div>
      <h3>Provisional suggestions</h3>
      {result.suggestions.length ? <ul>{result.suggestions.map((item, index) => <li key={`${item.eventId}-${index}`}>{item.skill}, player {playerLabel(fixtureText, item.playerId)}, {item.time ?? 'time unknown'} s, confidence {(item.confidence * 100).toFixed(0)}%</li>)}</ul> : <p>No suggestions. Check the enabled switches and observation evidence.</p>}
      <p className="hint">{result.resets.length} track resets. Review all identity and skill suggestions before using them.</p>
    </> : null}
    {onProject ? <ProposalQueue project={project} currentSet={currentSet} dirty={dirty} observations={result ? fixtureText : null} onProject={onProject} /> : null}
  </section>
}
