import { useState } from 'react'
import { attackTypeOf } from '../domain/attack.ts'
import type { FilterCriteria } from '../domain/filters.ts'
import { formatPlayer } from '../domain/project.ts'
import type { Project, SavedFilter } from '../schema.ts'

const OUTCOMES = ['play', 'kill', 'error', 'ace', 'dig', 'miss']

type Props = {
  project: Project
  criteria: FilterCriteria
  wholeMatch: boolean
  canSave: boolean
  onCriteria: (next: FilterCriteria) => void
  onWholeMatch: (next: boolean) => void
  onSave: (name: string) => void
  onLoad: (filter: SavedFilter) => void
  onClear: () => void
}

function unique(values: string[]): string[] {
  return [...new Set(values.filter(Boolean))].sort()
}

export function CourtFilters({ project, criteria, wholeMatch, canSave, onCriteria, onWholeMatch, onSave, onLoad, onClear }: Props) {
  const [name, setName] = useState('')
  const contacts = project.sets.flatMap((set) => set.rallies.flatMap((rally) => rally.contacts))
  const attackTypes = unique(contacts.filter((contact) => contact.skill === 'attack').map(attackTypeOf))
  const phases = unique(['reception', 'transition', ...contacts.map((contact) => contact.phase)])
  const teams = [['home', project.home], ['away', project.away]] as const
  const onCourt = criteria.onCourt ?? []

  function set<K extends keyof FilterCriteria>(key: K, value: FilterCriteria[K] | '') {
    const next = { ...criteria }
    if (value === '' || value === undefined) delete next[key]
    else next[key] = value
    onCriteria(next)
  }

  function select(label: string, value: string, onChange: (next: string) => void, options: Array<[string, string]>) {
    return (
      <label className="field">{label}
        <select aria-label={label} value={value} onChange={(event) => onChange(event.target.value)}>
          {options.map(([key, text]) => <option key={key} value={key}>{text}</option>)}
        </select>
      </label>
    )
  }

  return (
    <div className="stack">
      <div className="court-filters">
        {select('Sets', wholeMatch ? 'match' : 'set', (next) => onWholeMatch(next === 'match'), [['set', 'This set'], ['match', 'Whole match']])}
        {select('Hitter or player', criteria.playerId ?? '', (next) => set('playerId', next), [
          ['', 'Anyone'],
          ['unknown', 'Unknown'],
          ...teams.flatMap(([, team]) => team.players.map((player): [string, string] => [player.id, formatPlayer(player)])),
        ])}
        {select('Rotation number', String(criteria.rotation ?? ''), (next) => set('rotation', next ? Number(next) : ''), [
          ['', 'Any'],
          ...['1', '2', '3', '4', '5', '6'].map((value): [string, string] => [value, value]),
        ])}
        {select('Rotation of', criteria.rotationSide ?? '', (next) => set('rotationSide', next as 'home' | 'away' | ''), [
          ['', 'Side of the contact'],
          ['home', project.home.name],
          ['away', project.away.name],
        ])}
        {select('Play phase', criteria.phase ?? '', (next) => set('phase', next), [['', 'Any'], ...phases.map((value): [string, string] => [value, value])])}
        {select('Contact outcome', criteria.outcome ?? '', (next) => set('outcome', next), [
          ['', 'Any'],
          ...OUTCOMES.map((value): [string, string] => [value, value]),
        ])}
        {select('Pass grade', criteria.passGrade ?? '', (next) => set('passGrade', next as NonNullable<FilterCriteria['passGrade']> | ''), [
          ['', 'Any'],
          ['3', '3'],
          ['2', '2'],
          ['1', '1'],
          ['0', '0'],
          ['ungraded', 'Ungraded'],
        ])}
        {select('Attack type', criteria.attackType ?? '', (next) => set('attackType', next), [
          ['', 'Any'],
          ...attackTypes.map((value): [string, string] => [value, value === 'unset' ? 'Not recorded' : value]),
        ])}
        {select('Kill kind', criteria.killKind ?? '', (next) => set('killKind', next as 'floor' | 'block' | ''), [
          ['', 'Any'],
          ['floor', 'Clean floor kill'],
          ['block', 'Kill off the block'],
        ])}
      </div>
      <details>
        <summary>Players on court{onCourt.length ? ` (${onCourt.length} chosen)` : ''}</summary>
        <div className="court-filters">
          {teams.map(([side, team]) => (
            <fieldset key={side} className="stack">
              <legend>{team.name}</legend>
              {team.players.map((player) => (
                <label key={player.id}>
                  <input
                    type="checkbox"
                    checked={onCourt.includes(player.id)}
                    onChange={(event) => {
                      const next = event.target.checked ? [...onCourt, player.id] : onCourt.filter((id) => id !== player.id)
                      set('onCourt', next.length ? next : '')
                    }}
                  />
                  {' '}{formatPlayer(player)}
                </label>
              ))}
            </fieldset>
          ))}
        </div>
        <p className="hint">A rally matches when every chosen player is on court, after the recorded lineup changes.</p>
      </details>
      {criteria.result ? (
        <p className="hint">A saved filter also limits this to points {criteria.result}. Clear filters removes that.</p>
      ) : null}
      <div className="row court-saved">
        <label className="field">Filter name
          <input value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        <button disabled={!canSave || !name.trim()} onClick={() => onSave(name.trim())}>Save court filter</button>
        <button onClick={onClear}>Clear filters</button>
        {project.filters.map((filter) => (
          <button key={filter.name} onClick={() => { setName(filter.name); onLoad(filter) }}>Use {filter.name}</button>
        ))}
      </div>
    </div>
  )
}

/** Shows the court-only limits that a loaded saved filter adds to the report. */
export function CourtCriteriaNote({ project, criteria, onClear }: {
  project: Project
  criteria: FilterCriteria
  onClear: (next: FilterCriteria) => void
}) {
  const { passGrade, attackType, killKind, onCourt, ...rest } = criteria
  if (!passGrade && !attackType && !killKind && !onCourt?.length) return null
  const players = [...project.home.players, ...project.away.players]
  const parts = [
    passGrade ? `pass grade ${passGrade}` : null,
    attackType ? `attack type ${attackType}` : null,
    killKind ? (killKind === 'floor' ? 'clean floor kills' : 'kills off the block') : null,
    onCourt?.length ? `on court: ${onCourt.map((id) => players.find((player) => player.id === id)?.name ?? 'Unknown').join(', ')}` : null,
  ].filter(Boolean)
  return (
    <div className="row">
      <span className="hint">Court filters also apply: {parts.join('; ')}.</span>
      <button onClick={() => onClear(rest)}>Remove court filters</button>
    </div>
  )
}
