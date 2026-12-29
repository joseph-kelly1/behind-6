import { useEffect, useMemo, useState } from 'react'
import { ApiError } from '../api.ts'
import { canAdmin, canEditProject, canExport } from '../domain/access.ts'
import type { Project, Session } from '../schema.ts'
import { exportSeason, getSeason, importSeason, restoreSeason, type SeasonPlayer, type SeasonState } from '../season.ts'
import { SeasonAnalysisPanel } from './SeasonAnalysisPanel.tsx'

type Props = { session: Session; project: Project; dirty: boolean }
const EMPTY_PLAYERS: SeasonPlayer[] = []

function messageFor(error: unknown): string {
  if (error instanceof ApiError && typeof error.body === 'object' && error.body && 'detail' in error.body) {
    return String(error.body.detail)
  }
  return error instanceof Error ? error.message : 'The season request failed.'
}

function download(name: string, content: string) {
  const url = URL.createObjectURL(new Blob([content], { type: 'application/json' }))
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = name
  anchor.click()
  URL.revokeObjectURL(url)
}

function playerSourceKey(matchKey: string, source: SeasonPlayer['identitySources'][number]): string {
  return `${matchKey}:${source.side}:${source.playerId}`
}

export function SeasonPanel({ session, project, dirty }: Props) {
  const [season, setSeason] = useState<SeasonState | null>(null)
  const [tournament, setTournament] = useState('')
  const [selectedTournament, setSelectedTournament] = useState('')
  const [files, setFiles] = useState<File[]>([])
  const [includeCurrent, setIncludeCurrent] = useState(false)
  const [aliases, setAliases] = useState<Record<string, string | null>>({})
  const [linksOpen, setLinksOpen] = useState(false)
  const [measuresOpen, setMeasuresOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const canEdit = canEditProject(session)
  const canExportData = canExport(session)
  const canRestore = canAdmin(session)

  useEffect(() => {
    let alive = true
    getSeason().then((result) => {
      if (!alive) return
      setSeason(result)
    }).catch((reason: unknown) => {
      if (alive) setError(messageFor(reason))
    })
    return () => { alive = false }
  }, [])

  const current = selectedTournament
    ? season?.tournaments.find((item) => item.name === selectedTournament)?.report
    : season?.report
  const allPlayers = season?.report.players ?? EMPTY_PLAYERS
  const sourceRows = useMemo(() => {
    const matchKeys = new Map((season?.report.matches ?? []).map((match) => [match.id, match.matchKey]))
    return allPlayers.flatMap((player) => player.identitySources.map((source) => ({
      player,
      source,
      matchName: season?.report.matches.find((match) => match.id === source.matchId)?.name ?? source.matchId,
      key: playerSourceKey(matchKeys.get(source.matchId) ?? source.matchId, source),
    })))
  }, [allPlayers, season])

  async function onImport() {
    if (!canEdit) return
    setBusy(true)
    setError('')
    setStatus('')
    try {
      const imports = await Promise.all(files.map(async (file) => ({
        sourceName: file.name,
        project: JSON.parse(await file.text()) as unknown,
      })))
      const result = await importSeason({
        tournament: tournament.trim() || selectedTournament || 'Unassigned tournament',
        imports,
        updateCurrentProject: includeCurrent && !dirty,
        playerAliases: aliases,
      })
      setSeason(result)
      const count = result.imported.length + result.updated.length
      setStatus(`${count} match${count === 1 ? '' : 'es'} saved. ${result.skipped.length} unchanged.`)
      setFiles([])
      setAliases({})
      if (result.tournaments.length) setSelectedTournament(tournament.trim() || result.tournaments[0]?.name || '')
    } catch (reason) {
      setError(messageFor(reason))
    } finally {
      setBusy(false)
    }
  }

  async function onExport() {
    setBusy(true)
    setError('')
    try {
      const bundle = await exportSeason()
      download('behind6-season.json', JSON.stringify(bundle, null, 2))
      setStatus('Season bundle downloaded.')
    } catch (reason) {
      setError(messageFor(reason))
    } finally {
      setBusy(false)
    }
  }

  async function onRestore(file?: File) {
    if (!file || !canRestore) return
    if (!window.confirm('Replace this club season with the selected bundle? This replaces every imported match.')) return
    setBusy(true)
    setError('')
    try {
      const bundle = JSON.parse(await file.text()) as unknown
      const restored = await restoreSeason(bundle)
      setSeason(restored)
      setSelectedTournament(restored.tournaments[0]?.name ?? '')
      setAliases({})
      setStatus('Season bundle restored.')
    } catch (reason) {
      setError(messageFor(reason))
    } finally {
      setBusy(false)
    }
  }

  async function saveAliases() {
    if (!canEdit) return
    setBusy(true)
    setError('')
    try {
      const result = await importSeason({ tournament: tournament.trim() || selectedTournament || season?.tournaments[0]?.name || 'Unassigned tournament', imports: [], playerAliases: aliases })
      setSeason(result)
      setAliases({})
      setStatus('Player links saved.')
    } catch (reason) {
      setError(messageFor(reason))
    } finally {
      setBusy(false)
    }
  }

  return (
    <section className="season-panel stack" aria-labelledby="season-heading">
      <h2 id="season-heading">Season reports</h2>
      <p className="hint">Reports include reviewed stats. Unconfirmed rallies do not add player totals.</p>
      {error ? <p className="banner error" role="alert">{error}</p> : null}
      {status ? <p className="season-status" role="status">{status}</p> : null}
      {!season ? <p role="status">Loading season data…</p> : null}
      {season ? <>
        <div className="season-toolbar">
          <label className="field">
            Tournament report
            <select aria-label="Tournament report" value={selectedTournament} onChange={(event) => setSelectedTournament(event.target.value)}>
              <option value="">All tournaments</option>
              {season.tournaments.map((item) => <option key={item.name} value={item.name}>{item.name}</option>)}
            </select>
          </label>
          {canExportData ? <button onClick={onExport} disabled={busy}>Export season bundle</button> : null}
          {canRestore ? <label className="season-file-label">Restore season bundle
            <input aria-label="Restore season bundle" type="file" accept=".json,application/json" disabled={busy} onChange={(event) => { void onRestore(event.target.files?.[0]); event.currentTarget.value = '' }} />
          </label> : null}
        </div>
        {canEdit ? <div className="season-import">
          <h3>Import reviewed matches</h3>
          <div className="season-toolbar">
            <label className="field">Tournament name
              <input aria-label="Tournament name" value={tournament} onChange={(event) => setTournament(event.target.value)} placeholder={selectedTournament || 'Tournament name'} />
            </label>
            <label className="season-file-label">Project JSON files
              <input aria-label="Project JSON files" type="file" accept=".json,application/json" multiple disabled={busy} onChange={(event) => { setFiles(Array.from(event.target.files ?? [])); event.currentTarget.value = '' }} />
            </label>
            <label className="season-check">
              <input type="checkbox" checked={includeCurrent} disabled={busy || dirty} onChange={(event) => setIncludeCurrent(event.target.checked)} />
              Include saved current project: {project.name}
            </label>
            <button className="primary" disabled={busy || (!files.length && !includeCurrent)} onClick={onImport}>{busy ? 'Working…' : 'Import matches'}</button>
          </div>
          {dirty ? <p className="hint">Save the current project before adding it to the season.</p> : null}
          {files.length ? <p className="hint">{files.length} project file{files.length === 1 ? '' : 's'} selected.</p> : null}
        </div> : null}
        <details className="season-links" onToggle={(event) => setMeasuresOpen(event.currentTarget.open)}>
          <summary>Team and player measures</summary>
          {measuresOpen ? <SeasonAnalysisPanel canEdit={canEdit} canExport={canExportData} version={season} /> : null}
        </details>
        {current ? <>
          <h3>{selectedTournament || 'All tournaments'}</h3>
          <p className="hint">{current.matches.length} matches, {current.totals.sets} complete sets, {current.totals.homePoints + current.totals.awayPoints} points.</p>
          {current.rubricVersions && current.rubricVersions.length > 1 ? <p className="banner">These matches use different rubric versions: {current.rubricVersions.join(', ')}. Grades and club measures may not compare.</p> : null}
          <div className="season-table-wrap">
            <table>
              <thead><tr><th>Match</th><th>Sets</th><th>Score</th><th>Status</th></tr></thead>
              <tbody>{current.matches.map((match) => <tr key={match.id}>
                <td>{match.name}</td>
                <td>{match.sets.length}</td>
                <td>{match.sets.map((set) => `${set.homeScore} to ${set.awayScore}`).join(', ') || 'No scored sets'}</td>
                <td>{match.complete ? 'Complete' : 'Partial'}</td>
              </tr>)}</tbody>
            </table>
          </div>
          <div className="season-table-wrap">
            <table>
              <thead><tr><th>Team</th><th>Player</th><th>Matches</th><th>Attacks</th><th>Kills</th><th>Errors</th><th>Hit %</th><th>Aces</th><th>Digs</th><th>Assists</th><th>Blocks</th></tr></thead>
              <tbody>{current.players.map((player) => <tr key={player.playerKey}>
                <td>{player.team}</td><td>{player.name}</td><td>{player.matches}</td>
                <td>{player.stats.attackAttempts ?? 0}</td><td>{player.stats.attackKills ?? 0}</td><td>{player.stats.attackErrors ?? 0}</td>
                <td>{player.stats.hittingPct == null ? 'Not available' : player.stats.hittingPct.toFixed(3)}</td>
                <td>{player.stats.serveAces ?? 0}</td><td>{player.stats.digs ?? 0}</td><td>{player.stats.setAssists ?? 0}</td>
                <td>{player.stats.blockShares ?? 0}</td>
              </tr>)}</tbody>
            </table>
          </div>
          {canEdit && sourceRows.length ? <details className="season-links" onToggle={(event) => setLinksOpen(event.currentTarget.open)}>
            <summary>Link player records</summary>
            {linksOpen ? <div className="season-link-content">
            <p className="hint">Link two records only when they are the same player. Unknown contacts cannot be linked.</p>
            {sourceRows.map(({ player, source, key, matchName }) => <label className="season-link-row" key={key}>
              <span>{matchName}: {player.team}, {player.name}, player ID {source.playerId}</span>
              <select aria-label={`Link ${player.name} from ${matchName}`} value={aliases[key] === null ? '' : aliases[key] ?? player.playerKey} onChange={(event) => setAliases((value) => ({ ...value, [key]: event.target.value || null }))}>
                <option value="">Keep separate</option>
                {allPlayers.filter((target) => target.name !== 'Unknown' && target.identitySources.length > 0).map((target) => {
                  const firstSource = target.identitySources[0]
                  const matchName = season?.report.matches.find((match) => match.id === firstSource?.matchId)?.name ?? 'unknown match'
                  return <option key={target.playerKey} value={target.playerKey}>{target.team}, {target.name}, {matchName}, ID {firstSource?.playerId}</option>
                })}
              </select>
            </label>)}
            <button onClick={saveAliases} disabled={busy}>Save player links</button>
            </div> : null}
          </details> : null}
        </> : <p className="hint">Import a reviewed project to start a season report.</p>}
      </> : null}
    </section>
  )
}
