import { FLAG_RULES, NUMBER_RULES, RULE_PRESETS, ruleWarnings, usableRules, type FlagRule, type NumberRule, type RuleWarning, type Rules } from '../domain/rules.ts'
import type { Project } from '../schema.ts'

const NUMBER_LABELS: Record<NumberRule, string> = {
  pointsToWinSet: 'Points to win a set',
  pointsToWinDecidingSet: 'Points to win the deciding set',
  winBy: 'Win by',
  pointCap: 'Point cap',
  setsInMatch: 'Sets in the match',
  substitutionsPerSet: 'Substitutions per set',
}

const FLAG_LABELS: Record<FlagRule, string> = {
  reentryOnlyForReplacedPlayer: 'Return only for the replaced player',
  liberoMayServe: 'Libero may serve',
  liberoBackRowOnly: 'Libero stays in the back row',
}

export function RuleWarnings({ warnings }: { warnings: RuleWarning[] }) {
  if (warnings.length === 0) return null
  return (
    <ul className="event-list" aria-label="Rules warnings">
      {warnings.map((warning, index) => <li key={index}>{warning.message}</li>)}
    </ul>
  )
}

export function RulesPanel({ project, onChange }: { project: Project; onChange: (project: Project) => void }) {
  const rules = usableRules(project.rules)
  const set = (key: string, value: number | boolean | undefined) => {
    const next: Record<string, unknown> = { ...project.rules }
    if (value === undefined) delete next[key]
    else next[key] = value
    onChange({ ...project, rules: next })
  }
  const replace = (preset: Rules) => {
    const next: Record<string, unknown> = { ...project.rules }
    for (const key of [...Object.keys(NUMBER_RULES), ...FLAG_RULES]) delete next[key]
    onChange({ ...project, rules: { ...next, ...preset } })
  }
  return (
    <div className="stack">
      <h2>Competition rules</h2>
      <p className="hint">A rule left empty is not checked. Rules add warnings. They do not change scores or stats.</p>
      <div className="row">
        {RULE_PRESETS.map((preset) => (
          <button key={preset.name} onClick={() => replace(preset.rules)}>Use {preset.name} rules</button>
        ))}
        <button onClick={() => replace({})}>Clear rules</button>
      </div>
      <div className="grid-2">
        {(Object.keys(NUMBER_RULES) as NumberRule[]).map((key) => (
          <label className="field" key={key}>{NUMBER_LABELS[key]}
            <input
              type="number"
              min={NUMBER_RULES[key]}
              value={rules[key] ?? ''}
              onChange={(event) => {
                const text = event.target.value
                const value = Number(text)
                if (!text) set(key, undefined)
                else if (Number.isInteger(value) && value >= NUMBER_RULES[key]) set(key, value)
              }}
            />
          </label>
        ))}
        {FLAG_RULES.map((key) => (
          <label className="field" key={key}>{FLAG_LABELS[key]}
            <select value={rules[key] === undefined ? '' : String(rules[key])} onChange={(event) => set(key, event.target.value ? event.target.value === 'true' : undefined)}>
              <option value="">Not set</option>
              <option value="true">Yes</option>
              <option value="false">No</option>
            </select>
          </label>
        ))}
      </div>
      <RuleWarnings warnings={ruleWarnings(project)} />
    </div>
  )
}
