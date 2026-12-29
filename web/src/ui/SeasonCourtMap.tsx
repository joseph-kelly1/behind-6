import { useState } from 'react'
import { courtToSvg, SVG, toDisplayPoint } from '../domain/court.ts'
import type { Point, Side } from '../schema.ts'
import type { SeasonAnalysis } from '../seasonAnalysis.ts'

const COLORS: Record<string, string> = { kill: '#007151', ace: '#007151', error: '#c6321f' }

function place(point: Point, near: Side) {
  return courtToSvg(toDisplayPoint(point, near, 'team'))
}

export function SeasonCourtMap({ court }: { court: SeasonAnalysis['court'] }) {
  const [skill, setSkill] = useState<'attack' | 'serve'>('attack')
  const counts = court.counts[skill]
  const drawn = court.paths.flatMap((path) => path.skill === skill && path.origin && path.end
    ? [{ path, start: place(path.origin, path.near), end: place(path.end, path.near),
      estimated: path.origin.estimated === true || path.end.estimated === true }]
    : [])
  const estimates = drawn.filter((item) => item.estimated).length
  return (
    <div className="stack">
      <h4>Season court map</h4>
      <label className="field">Paths
        <select aria-label="Court map paths" value={skill} onChange={(event) => setSkill(event.target.value as 'attack' | 'serve')}>
          <option value="attack">Attacks</option>
          <option value="serve">Serves</option>
        </select>
      </label>
      <p className="hint">{counts.mapped} mapped, {counts.unmapped} unmapped. Our team is on the left in every match. Green scored, red was an error.
        {estimates ? ` ${estimates} ${estimates === 1 ? 'path uses an estimated point and is' : 'paths use an estimated point and are'} dashed.` : ''}
      </p>
      <svg className="court-svg" viewBox={`0 0 ${SVG.width} ${SVG.height}`} role="img" aria-label={`Season ${skill} paths`}>
        <rect width="100%" height="100%" fill="#14575c" />
        <rect x={SVG.padX} y={SVG.padY} width={SVG.courtW} height={SVG.courtH} fill="#f3cf98" stroke="white" strokeWidth="3" />
        <path d="M250 55V325M430 55V325" stroke="#fffdf4" strokeWidth="3" />
        <path d="M340 42V338" stroke="#143439" strokeWidth="5" />
        <g textAnchor="middle" fill="white" fontSize="12" fontWeight="600">
          <text x="205" y="31">OUR TEAM</text>
          <text x="475" y="31">OPPONENTS</text>
        </g>
        {drawn.map(({ path, start, end, estimated }) => {
          const color = COLORS[path.outcome] ?? '#184fc7'
          return <g key={`${path.matchId}:${path.setId}:${path.rallyId}:${path.contactId}`} data-testid="season-path">
            <line x1={start.x} y1={start.y} x2={end.x} y2={end.y} stroke={color} strokeWidth="2.5" strokeDasharray={estimated ? '7 5' : undefined} />
            <circle cx={start.x} cy={start.y} r="4" fill="white" stroke={color} strokeWidth="2" />
            <circle cx={end.x} cy={end.y} r="4" fill={color} />
          </g>
        })}
      </svg>
    </div>
  )
}
