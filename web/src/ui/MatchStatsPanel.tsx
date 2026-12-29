import { useMemo, useState } from 'react'
import { matchStats, showRate, type MatchStats, type PlayerStatRow, type TeamStatRow } from '../domain/matchStats.ts'
import { playerLabel } from '../domain/project.ts'
import type { Project, Side } from '../schema.ts'

type SortKey = 'rotation' | 'sideOutRate' | 'breakPointRate' | 'attackHittingPct' | 'pointsScored' | 'pointsConceded'

type Props = {
  project: Project
  setId?: string
  stats: MatchStats
  rotationTeam: Side
  rotation: number | ''
  onRotationTeam: (team: Side) => void
  onRotation: (rotation: number | '') => void
  onOpenRally: (rallyId: string) => void
}

function teamRow(stats: MatchStats, team: Side): TeamStatRow | undefined {
  return stats.teams.find((row) => row.team === team) as TeamStatRow | undefined
}

function metric(row: TeamStatRow | undefined, key: SortKey): number {
  if (!row || key === 'rotation') {
    return 0
  }
  const value = row[key]
  return typeof value === 'number' ? value : -1
}

export function localOrRemoteStats(project: Project, remote: MatchStats | null, setId: string | undefined, rotationTeam: Side, rotation: number | ''): MatchStats {
  if (remote?.rotationRows?.length === 6 && remote.players.length > 0) {
    return remote
  }
  return matchStats(project, { setId, rotationTeam, rotation: rotation === '' ? undefined : rotation })
}

export function MatchStatsPanel({
  project,
  setId,
  stats,
  rotationTeam,
  rotation,
  onRotationTeam,
  onRotation,
  onOpenRally,
}: Props) {
  const [sortKey, setSortKey] = useState<SortKey>('rotation')
  const [sortDir, setSortDir] = useState<'asc' | 'desc'>('asc')
  const home = teamRow(stats, 'home')
  const away = teamRow(stats, 'away')
  const rotationRows = useMemo(() => {
    const rows = stats.rotationRows.map((row) => {
      const reference = row.teams.find((item) => item.team === rotationTeam) as TeamStatRow | undefined
      return { rotation: row.rotation, team: reference }
    })
    return [...rows].sort((a, b) => {
      const left = sortKey === 'rotation' ? a.rotation : metric(a.team, sortKey)
      const right = sortKey === 'rotation' ? b.rotation : metric(b.team, sortKey)
      return sortDir === 'asc' ? left - right : right - left
    })
  }, [stats.rotationRows, rotationTeam, sortKey, sortDir])

  function toggleSort(next: SortKey) {
    if (sortKey === next) {
      setSortDir((value) => (value === 'asc' ? 'desc' : 'asc'))
      return
    }
    setSortKey(next)
    setSortDir(next === 'rotation' ? 'asc' : 'desc')
  }

  return (
    <div className="stack">
      <h2>Rotation stats</h2>
      <p className="hint">
        Counts use the selected team rotation before each rally. A side out stays on the receiving rotation.
        Opponent plays count while that team is in the chosen rotation. Replay does not advance rotation.
        {setId ? ' Totals cover this set.' : ' Totals cover the whole match.'}
        {stats.partial ? ' Some sets are still partial.' : ''}
        {` Rubric ${stats.rubricVersion}.`}
      </p>
      <div className="grid-2">
        <label className="field">
          Reference team
          <select
            aria-label="Reference team"
            value={rotationTeam}
            onChange={(event) => onRotationTeam(event.target.value === 'away' ? 'away' : 'home')}
          >
            <option value="home">{project.home.name}</option>
            <option value="away">{project.away.name}</option>
          </select>
        </label>
        <label className="field">
          Rotation
          <select
            aria-label="Rotation filter"
            value={rotation}
            onChange={(event) => onRotation(event.target.value ? Number(event.target.value) : '')}
          >
            <option value="">All rotations</option>
            {[1, 2, 3, 4, 5, 6].map((value) => (
              <option key={value} value={value}>
                Rotation {value}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="table-wrap"><table>
        <thead>
          <tr>
            <th><button onClick={() => toggleSort('rotation')}>Rotation</button></th>
            <th><button onClick={() => toggleSort('sideOutRate')}>Side out</button></th>
            <th><button onClick={() => toggleSort('breakPointRate')}>Break point</button></th>
            <th><button onClick={() => toggleSort('attackHittingPct')}>Hit %</button></th>
            <th><button onClick={() => toggleSort('pointsScored')}>Scored</button></th>
            <th><button onClick={() => toggleSort('pointsConceded')}>Conceded</button></th>
            <th>Film</th>
          </tr>
        </thead>
        <tbody>
          {rotationRows.map((row) => (
            <tr key={row.rotation}>
              <td>
                <button aria-pressed={rotation === row.rotation} onClick={() => onRotation(row.rotation)}>
                  {row.rotation}
                </button>
              </td>
              <td>{showRate(row.team?.sideOutRateDisplay, row.team?.sideOutRate)} · {row.team?.sideOuts ?? 0}/{row.team?.sideOutAttempts ?? 0}</td>
              <td>{showRate(row.team?.breakPointRateDisplay, row.team?.breakPointRate)} · {row.team?.breakPoints ?? 0}/{row.team?.breakPointAttempts ?? 0}</td>
              <td>{showRate(row.team?.attackHittingPctDisplay, row.team?.attackHittingPct)}</td>
              <td>{row.team?.pointsScored ?? 0}</td>
              <td>{row.team?.pointsConceded ?? 0}</td>
              <td>
                <button onClick={() => row.team?.rallyIds[0] && onOpenRally(row.team.rallyIds[0])} disabled={!row.team?.rallyIds.length}>
                  {row.team?.rallyIds.length ?? 0} rallies
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table></div>
      <h2>Team measures</h2>
      <div className="table-wrap"><table>
        <thead>
          <tr>
            <th>Team</th>
            <th>Side out</th>
            <th>Break point</th>
            <th>First attack</th>
            <th>Transition</th>
            <th>Defense</th>
            <th>Hit %</th>
            <th>Unknown contacts</th>
          </tr>
        </thead>
        <tbody>
          {[home, away].map((row) => (
            <tr key={row?.team ?? 'missing'}>
              <td>{row?.team === 'away' ? project.away.name : project.home.name}</td>
              <td>{showRate(row?.sideOutRateDisplay, row?.sideOutRate)}</td>
              <td>{showRate(row?.breakPointRateDisplay, row?.breakPointRate)}</td>
              <td>{showRate(row?.firstAttackConversionDisplay, row?.firstAttackConversion)}</td>
              <td>{showRate(row?.transitionKillRateDisplay, row?.transitionKillRate)}</td>
              <td>{showRate(row?.defensiveSuccessRateDisplay, row?.defensiveSuccessRate)}</td>
              <td>{showRate(row?.attackHittingPctDisplay, row?.attackHittingPct)}</td>
              <td>{row?.unknownContacts ?? 0}</td>
            </tr>
          ))}
        </tbody>
      </table></div>
      <h2>Player totals</h2>
      <div className="table-wrap"><table>
        <thead>
          <tr>
            <th>Player</th>
            <th>Attacks</th>
            <th>Kills</th>
            <th>Hit %</th>
            <th>Aces</th>
            <th>Serve in</th>
            <th>Pass +</th>
            <th>Assists</th>
            <th>Digs</th>
            <th>Blocks</th>
            <th>Film</th>
          </tr>
        </thead>
        <tbody>
          {stats.players.map((row: PlayerStatRow) => (
            <tr key={`${row.team}-${row.playerId ?? 'unknown'}`}>
              <td>{playerLabel(project, row.team, row.playerId)}</td>
              <td>{row.attackAttempts}</td>
              <td>{row.attackKills}</td>
              <td>{showRate(row.attackHittingPctDisplay, row.attackHittingPct)}</td>
              <td>{row.serveAces}</td>
              <td>{showRate(row.serveInRateDisplay, row.serveInRate)}</td>
              <td>{showRate(row.receptionPositiveRateDisplay, row.receptionPositiveRate)}</td>
              <td>{row.setAssists}</td>
              <td>{row.digs}</td>
              <td>{row.blockSharesDisplay}</td>
              <td>
                <button onClick={() => row.rallyIds[0] && onOpenRally(row.rallyIds[0])} disabled={row.rallyIds.length === 0}>
                  {row.rallyIds.length} rallies
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table></div>
      {rotation !== '' ? (
        <div className="event-list">
          {(teamRow(stats, rotationTeam)?.rallyIds ?? []).map((rallyId) => (
            <button key={rallyId} onClick={() => onOpenRally(rallyId)}>
              Watch contributing rally {rallyId}
            </button>
          ))}
        </div>
      ) : null}
    </div>
  )
}
