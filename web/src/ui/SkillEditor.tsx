import type { Contact, MatchSet, Project, Rally, Side, Skill } from '../schema.ts'
import { playerLabel, teamOf, updateContact } from '../domain/project.ts'

const SKILLS: Skill[] = ['serve', 'reception', 'set', 'attack', 'block', 'dig']
const OUTCOMES: Record<Skill, string[]> = {
  attack: ['play', 'kill', 'error'],
  serve: ['play', 'ace', 'error'],
  reception: ['play', 'error'],
  set: ['play', 'error'],
  dig: ['dig', 'play', 'error', 'miss'],
  block: ['play', 'kill', 'error'],
}

type Props = {
  project: Project
  set: MatchSet
  rally: Rally
  contact: Contact
  onCourtIds: string[]
  onChange: (next: MatchSet) => void
  disabled?: boolean
}

export function SkillEditor({ project, set, rally, contact, onCourtIds, onChange, disabled = false }: Props) {
  const roster = teamOf(project, contact.team).players
  const onCourt = roster.filter((player) => onCourtIds.includes(player.id))
  const bench = roster.filter((player) => !onCourtIds.includes(player.id))

  function patch(next: Partial<Contact>) {
    if (disabled) return
    onChange(updateContact(set, rally.id, contact.id, next))
  }

  return (
    <fieldset className="stack" disabled={disabled} style={{ border: 0, margin: 0, padding: 0 }}>
      <label className="field">Team
        <select value={contact.team} onChange={(event) => patch({ team: event.target.value as Side, playerId: null })}>
          <option value="home">{project.home.name}</option>
          <option value="away">{project.away.name}</option>
        </select>
      </label>
      <label className="field">Player
        <select value={contact.playerId ?? ''} onChange={(event) => patch({ playerId: event.target.value || null })}>
          <option value="">Unknown</option>
          {onCourt.map((player) => (
            <option key={player.id} value={player.id}>On court #{player.number} {player.name}</option>
          ))}
          {bench.map((player) => (
            <option key={player.id} value={player.id}>#{player.number} {player.name}</option>
          ))}
        </select>
      </label>
      <div className="grid-2">
        <label className="field">Skill
          <select value={contact.skill} onChange={(event) => patch({ skill: event.target.value as Skill })}>
            {SKILLS.map((skill) => <option key={skill} value={skill}>{skill}</option>)}
          </select>
        </label>
        <label className="field">Outcome
          <select value={contact.outcome} onChange={(event) => patch({ outcome: event.target.value })}>
            {OUTCOMES[contact.skill].map((outcome) => <option key={outcome} value={outcome}>{outcome}</option>)}
            {OUTCOMES[contact.skill].includes(contact.outcome) ? null : <option value={contact.outcome}>{contact.outcome || 'unset'}</option>}
          </select>
        </label>
      </div>
      <div className="grid-2">
        <label className="field">Grade
          <input value={contact.grade} onChange={(event) => patch({ grade: event.target.value })} />
        </label>
        <label className="field">Phase
          <input value={contact.phase} onChange={(event) => patch({ phase: event.target.value })} />
        </label>
      </div>
      <EstimateFields rally={rally} contact={contact} onPatch={patch} />
      <div className="grid-2">
        <label className="field">Type
          <input value={contact.type ?? ''} onChange={(event) => patch({ type: event.target.value })} />
        </label>
        <label className="field">Target
          <input value={contact.target ?? ''} onChange={(event) => patch({ target: event.target.value })} />
        </label>
      </div>
      {contact.skill === 'set' ? (
        <div className="grid-2">
          <label className="field">Tempo
            <input value={contact.tempo ?? ''} onChange={(event) => patch({ tempo: event.target.value })} />
          </label>
          <label className="field">Linked attack
            <select value={contact.linkedId ?? ''} onChange={(event) => patch({ linkedId: event.target.value || null })}>
              <option value="">None</option>
              {rally.contacts.filter((item) => item.skill === 'attack').map((item) => (
                <option key={item.id} value={item.id}>{item.time.toFixed(2)}s {playerLabel(project, item.team, item.playerId)}</option>
              ))}
            </select>
          </label>
        </div>
      ) : null}
      {contact.skill === 'set' ? (
        <label className="field">
          <input type="checkbox" checked={contact.assist === true} onChange={(event) => patch({ assist: event.target.checked })} /> Assist credit
        </label>
      ) : null}
      {contact.skill === 'dig' ? (
        <div className="stack">
          <label className="field"><input type="checkbox" checked={contact.opportunity === true} onChange={(event) => patch({ opportunity: event.target.checked })} /> Playable opportunity</label>
          <label className="field"><input type="checkbox" checked={contact.controlled === true} onChange={(event) => patch({ controlled: event.target.checked })} /> Controlled dig</label>
          <label className="field"><input type="checkbox" checked={contact.disputed === true} onChange={(event) => patch({ disputed: event.target.checked })} /> Disputed</label>
        </div>
      ) : null}
      {contact.skill === 'block' ? (
        <div className="stack">
          <label className="field">Block credit
            <select value={contact.blockCredit ?? ''} onChange={(event) => patch({ blockCredit: (event.target.value || null) as Contact['blockCredit'] })}>
              <option value="">Unset</option>
              <option value="solo">solo</option>
              <option value="assist">assist</option>
              <option value="touch">touch</option>
              <option value="deflection">deflection</option>
              <option value="error">error</option>
            </select>
          </label>
          <fieldset className="stack">
            <legend>Participating blockers</legend>
            {roster.map((player) => {
              const checked = (contact.participants ?? []).includes(player.id)
              return (
                <label key={player.id} className="field">
                  <input
                    type="checkbox"
                    checked={checked}
                    onChange={(event) => {
                      const current = new Set(contact.participants ?? [])
                      if (event.target.checked) current.add(player.id)
                      else current.delete(player.id)
                      patch({ participants: [...current] })
                    }}
                  />
                  #{player.number} {player.name}
                </label>
              )
            })}
          </fieldset>
        </div>
      ) : null}
      <label className="field">Linked contact
        <select value={contact.linkedId ?? contact.nextId ?? ''} onChange={(event) => patch({ linkedId: event.target.value || null, nextId: event.target.value || contact.nextId })}>
          <option value="">None</option>
          {rally.contacts.filter((item) => item.id !== contact.id).map((item) => (
            <option key={item.id} value={item.id}>{item.time.toFixed(2)}s {item.skill}</option>
          ))}
        </select>
      </label>
    </fieldset>
  )
}

function EstimateFields({ rally, contact, onPatch }: { rally: Rally; contact: Contact; onPatch: (next: Partial<Contact>) => void }) {
  const linked = rally.contacts.find((item) => item.id === contact.nextId)?.origin
  const end = linked ?? contact.end
  return (
    <div className="stack">
      <label className="field">
        <span>
          <input
            type="checkbox"
            disabled={!contact.origin}
            checked={contact.origin?.estimated === true}
            onChange={(event) => contact.origin && onPatch({ origin: { ...contact.origin, estimated: event.target.checked } })}
          />
          {' '}Origin is an estimate
        </span>
      </label>
      <label className="field">
        <span>
          <input
            type="checkbox"
            disabled={!end || Boolean(linked)}
            checked={end?.estimated === true}
            onChange={(event) => contact.end && onPatch({ end: { ...contact.end, estimated: event.target.checked } })}
          />
          {' '}End is an estimate{linked ? ' (follows the next contact origin)' : ''}
        </span>
      </label>
    </div>
  )
}
