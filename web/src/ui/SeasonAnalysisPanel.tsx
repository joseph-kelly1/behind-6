import { useEffect, useRef, useState } from 'react'
import { ApiError } from '../api.ts'
import {
  getSeasonAnalysis, getSeasonPlays, measureText, NO_FILTERS, seasonCsvUrl, setSeasonDate,
  type Measure, type SeasonAnalysis, type SeasonFilters, type SeasonPlays,
} from '../seasonAnalysis.ts'
import { SeasonCourtMap } from './SeasonCourtMap.tsx'

type Props = { canEdit: boolean; canExport: boolean; version: unknown }

function messageFor(error: unknown): string {
  if (error instanceof ApiError && typeof error.body === 'object' && error.body && 'detail' in error.body) {
    return String(error.body.detail)
  }
  return error instanceof Error ? error.message : 'The season request failed.'
}

function MatchDate({ entry, onSaved, onError }: {
  entry: SeasonAnalysis['entries'][number]
  onSaved: () => void
  onError: (message: string) => void
}) {
  const [value, setValue] = useState(entry.playedAt ?? '')
  async function save() {
    try {
      await setSeasonDate(entry.matchKey, value || null)
      onSaved()
    } catch (reason) {
      onError(messageFor(reason))
    }
  }
  return <div className="row">
    <label className="field">{entry.name} ({entry.playedAt ?? 'date unknown'})
      <input type="date" aria-label={`Match date for ${entry.name}`} value={value} onChange={(event) => setValue(event.target.value)} />
    </label>
    <button onClick={() => void save()} aria-label={`Save date for ${entry.name}`}>Save date</button>
  </div>
}

export function SeasonAnalysisPanel({ canEdit, canExport, version }: Props) {
  const [filters, setFilters] = useState<SeasonFilters>(NO_FILTERS)
  const [report, setReport] = useState<SeasonAnalysis | null>(null)
  const [plays, setPlays] = useState<(SeasonPlays & { who: string }) | null>(null)
  const [error, setError] = useState('')
  const [saved, setSaved] = useState(0)
  const playsRef = useRef<HTMLElement | null>(null)

  // The plays appear below the tables, often off screen from the button that asked for them.
  useEffect(() => {
    if (!plays) return
    playsRef.current?.scrollIntoView?.({ block: 'nearest' })
    playsRef.current?.focus({ preventScroll: true })
  }, [plays])

  useEffect(() => {
    let alive = true
    getSeasonAnalysis(filters).then((result) => {
      if (!alive) return
      setReport(result)
      setPlays(null)
      setError('')
    }).catch((reason: unknown) => {
      if (alive) setError(messageFor(reason))
    })
    return () => { alive = false }
  }, [filters, version, saved])

  function choose(change: Partial<SeasonFilters>) {
    setFilters((current) => ({ ...current, ...change }))
  }

  async function showPlays(measure: Measure, of: string, who: string) {
    try {
      setPlays({ ...await getSeasonPlays(filters, measure.key, of), who })
      setError('')
    } catch (reason) {
      setError(messageFor(reason))
    }
  }

  if (!report) return error ? <p className="banner error" role="alert">{error}</p> : <p role="status">Loading measures…</p>

  const chosen = report.teams.find((team) => team.key === filters.team)
  const playerName = report.playerOptions.find((item) => item.key === filters.player)?.name

  return (
    <div className="stack season-measures">
      {error ? <p className="banner error" role="alert">{error}</p> : null}
      <div className="season-toolbar">
        <label className="field">Our team
          <select aria-label="Our team" value={filters.team} onChange={(event) => choose({ team: event.target.value, opponent: '', player: '' })}>
            <option value="">Choose our team</option>
            {report.teams.map((team) => <option key={team.key} value={team.key}>{team.name} ({team.matches} matches)</option>)}
          </select>
        </label>
        <label className="field">Tournament
          <select aria-label="Filter by tournament" value={filters.tournament} onChange={(event) => choose({ tournament: event.target.value })}>
            <option value="">Every tournament</option>
            {report.tournaments.map((name) => <option key={name} value={name}>{name}</option>)}
          </select>
        </label>
        <label className="field">Opponent
          <select aria-label="Filter by opponent" value={filters.opponent} disabled={!filters.team} onChange={(event) => choose({ opponent: event.target.value })}>
            <option value="">Every opponent</option>
            {report.opponents.map((item) => <option key={item.key} value={item.key}>{item.name ?? 'Unknown opponent'}</option>)}
          </select>
        </label>
        <label className="field">From date
          <input type="date" aria-label="From date" value={filters.dateFrom} onChange={(event) => choose({ dateFrom: event.target.value })} />
        </label>
        <label className="field">To date
          <input type="date" aria-label="To date" value={filters.dateTo} onChange={(event) => choose({ dateTo: event.target.value })} />
        </label>
        <label className="field">Player
          <select aria-label="Filter by player" value={filters.player} disabled={!filters.team} onChange={(event) => choose({ player: event.target.value })}>
            <option value="">Every player</option>
            {report.playerOptions.map((item) => <option key={item.key} value={item.key}>{item.name}</option>)}
          </select>
        </label>
        <label className="field">Sets
          <select aria-label="Set status" value={filters.sets} onChange={(event) => choose({ sets: event.target.value as SeasonFilters['sets'] })}>
            <option value="all">All sets</option>
            <option value="complete">Complete sets only</option>
          </select>
        </label>
      </div>
      {chosen && chosen.names.length > 1 ? <p className="hint">These spellings count as one team: {chosen.names.map((name) => `"${name}"`).join(', ')}.</p> : null}
      {!filters.team ? <p className="hint">Choose our team to see measures. A team can be home in one match and away in another.</p> : null}
      <p className="hint" data-testid="season-counts">
        {report.counts.matches} matches, {report.counts.sets} sets and {filters.team ? `${report.counts.rallies} scored rallies` : 'no team chosen'} in this selection.
        {report.counts.unknownDates ? ` ${report.counts.unknownDates} matches with an unknown date are left out by the date filter.` : ''}
      </p>
      {report.warnings.map((warning) => <p className="banner" key={warning}>{warning}</p>)}
      {canEdit && report.entries.length ? <details className="season-links">
        <summary>Match dates</summary>
        {report.entries.map((entry) => <MatchDate key={`${entry.matchKey}:${entry.playedAt}`} entry={entry} onSaved={() => setSaved((value) => value + 1)} onError={setError} />)}
      </details> : null}

      {report.team ? <>
        <div className="season-table-wrap">
          <table aria-label="Included matches">
            <thead><tr><th>Date</th><th>Match</th><th>Our team</th><th>Opponent</th><th>Rubric</th></tr></thead>
            <tbody>{report.matches.map((match) => <tr key={match.matchId}>
              <td>{match.playedAt ?? 'Unknown'}</td><td>{match.name}</td>
              <td>{match.ourName} ({match.side})</td><td>{match.opponent ?? 'Unknown'}</td><td>{match.rubricVersion}</td>
            </tr>)}</tbody>
          </table>
        </div>
        {canExport ? <p><a href={seasonCsvUrl(filters)} download="behind6-season.csv">Download season CSV</a></p> : null}

        <h4>Team measures</h4>
        <p className="hint">Rates add up the numerators and denominators of every match. Reception grades use the club rubric.</p>
        <div className="season-table-wrap">
          <table aria-label="Team measures">
            <thead><tr><th>Measure</th><th>Value</th><th>Plays</th></tr></thead>
            <tbody>{report.team.map((measure) => <tr key={measure.key}>
              <th scope="row">{measure.label}</th>
              <td>{measureText(measure)}</td>
              <td><button aria-label={`Show plays for ${measure.label}`} onClick={() => void showPlays(measure, '', 'Team')}>Show</button></td>
            </tr>)}</tbody>
          </table>
        </div>

        <h4>Players</h4>
        <div className="season-table-wrap">
          <table aria-label="Player measures">
            <thead><tr><th>Player</th><th>Matches</th>{report.players[0]?.measures.map((measure) => <th key={measure.key}>{measure.label}</th>)}</tr></thead>
            <tbody>{report.players.map((player) => <tr key={player.playerKey}>
              <th scope="row">{player.number ? `${player.number} ` : ''}{player.label}</th>
              <td>{player.matches}</td>
              {player.measures.map((measure) => <td key={measure.key}>
                <button aria-label={`Show plays for ${player.label}, ${measure.label}`} onClick={() => void showPlays(measure, player.playerKey, player.label)}>{measureText(measure)}</button>
              </td>)}
            </tr>)}</tbody>
          </table>
        </div>

        {plays ? <section ref={playsRef} tabIndex={-1} className="stack" aria-label="Contributing plays">
          <h4>{plays.who}: {plays.label}</h4>
          {plays.matches.length ? <>
            <p className="hint">The season bundle has no film. To play these rallies, open the match backup for each match below.</p>
            <ul className="event-list">{plays.matches.map((match) => <li key={match.matchId}>
              {match.name}{match.sourceName ? ` (${match.sourceName})` : ''}, {match.playedAt ?? 'date unknown'}. Needs its match backup.
              <ul>{match.rallies.map((rally) => <li key={`${rally.setId}:${rally.rallyId}`}>
                {rally.setName}, rally {rally.number} (ID {rally.rallyId}): {rally.denominator === null ? rally.numerator : `${rally.numerator}/${rally.denominator}`}
              </li>)}</ul>
            </li>)}</ul>
          </> : <p className="hint">No rallies contribute to this total.</p>}
        </section> : null}

        <h4>Match by match: {playerName ?? chosen?.name}</h4>
        <div className="season-table-wrap">
          <table aria-label="Match by match">
            <thead><tr><th>Date</th><th>Match</th><th>Opponent</th>{report.matchRows[0]?.measures.map((measure) => <th key={measure.key}>{measure.label}</th>)}</tr></thead>
            <tbody>{report.matchRows.map((row) => <tr key={row.matchId}>
              <td>{row.playedAt ?? 'Unknown'}</td><th scope="row">{row.name}</th><td>{row.opponent ?? 'Unknown'}</td>
              {row.measures.map((measure) => <td key={measure.key}>{measureText(measure)}</td>)}
            </tr>)}</tbody>
          </table>
        </div>

        <SeasonCourtMap court={report.court} />
      </> : null}
    </div>
  )
}
