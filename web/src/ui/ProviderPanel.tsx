import { useEffect, useMemo, useState } from 'react'
import {
  DEFAULT_PROVIDER_SETTINGS,
  getProviderSettings,
  revokeProviderGrant,
  runProviderCheck,
  saveProviderGrant,
  saveProviderSettings,
  type ProviderCheckResponse,
  type ProviderDataType,
  type ProviderGrant,
  type ProviderSettings,
  type ProviderSettingsResponse,
  type ProviderTool,
} from '../providers.ts'
import type { Member, Project, Session } from '../schema.ts'
import './ProviderPanel.css'

export type ProviderPanelProps = {
  session: Session
  project: Project
  members: Member[]
  dirty: boolean
}

const TOOL_LABELS: Record<ProviderTool, string> = {
  summary: 'Match summary',
  ambiguous_action_review: 'Ambiguous action review',
  jersey_review: 'Jersey review',
}
const DATA_LABELS: Record<ProviderDataType, string> = {
  aggregate_stats: 'Aggregate statistics',
  cropped_images: 'Cropped images',
  short_clips: 'Short clips',
}
const TOOL_DATA: Record<ProviderTool, ProviderDataType[]> = {
  summary: ['aggregate_stats'],
  ambiguous_action_review: ['aggregate_stats', 'short_clips'],
  jersey_review: ['cropped_images'],
}

function money(cents: number | null | undefined) {
  return cents == null ? 'Unknown' : `$${(cents / 100).toFixed(2)}`
}

function errorMessage(error: unknown, fallback: string) {
  if (error instanceof Error && 'body' in error && typeof error.body === 'object' && error.body !== null && 'detail' in error.body && typeof error.body.detail === 'string') {
    return `${fallback} ${error.body.detail}`
  }
  if (error instanceof Error) return `${fallback} ${error.message}`
  return fallback
}

export function ProviderPanel({ session, project, members, dirty }: ProviderPanelProps) {
  const isAdmin = session.user?.role === 'admin'
  const memberId = session.user?.id ?? ''
  const coaches = members.filter((member) => member.role === 'coach' && !member.revoked)
  const [response, setResponse] = useState<ProviderSettingsResponse | null>(null)
  const [settings, setSettings] = useState<ProviderSettings>(DEFAULT_PROVIDER_SETTINGS)
  const [loading, setLoading] = useState(true)
  const [saving, setSaving] = useState(false)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')
  const [status, setStatus] = useState('')
  const [selectedTool, setSelectedTool] = useState<ProviderTool>('summary')
  const [selectedProvider, setSelectedProvider] = useState<'simulated' | 'openai'>('simulated')
  const [selectedSet, setSelectedSet] = useState(project.sets[0]?.id ?? '')
  const [grantMember, setGrantMember] = useState(coaches[0]?.id ?? '')
  const [grantTool, setGrantTool] = useState<ProviderTool>('summary')
  const [grantData, setGrantData] = useState<ProviderDataType[]>(['aggregate_stats'])
  const [grantMax, setGrantMax] = useState(50)
  const [grantExternalOverride, setGrantExternalOverride] = useState<boolean | null>(null)
  const [lastResult, setLastResult] = useState<ProviderCheckResponse | null>(null)

  useEffect(() => {
    let active = true
    getProviderSettings().then((loaded) => {
      if (!active) return
      setResponse(loaded)
      setSettings(loaded.settings)
    }).catch((cause: unknown) => {
      if (active) setError(errorMessage(cause, 'Could not load provider settings.'))
    }).finally(() => {
      if (active) setLoading(false)
    })
    return () => { active = false }
  }, [])

  const effectiveGrantMember = coaches.some((coach) => coach.id === grantMember) ? grantMember : coaches[0]?.id ?? ''
  const currentGrantExternal = Boolean(response?.grants.find((item) => item.memberId === effectiveGrantMember && item.tool === grantTool)?.externalSummary)
  const grantExternal = grantExternalOverride ?? currentGrantExternal

  const ownGrant = useMemo(
    () => response?.grants.find((grant) => grant.memberId === memberId && grant.tool === selectedTool),
    [memberId, response?.grants, selectedTool],
  )
  const sets = project.sets
  const effectiveSetId = sets.some((set) => set.id === selectedSet) ? selectedSet : sets[0]?.id ?? ''
  const canRun = Boolean(
    response && settings.enabled && settings.tools[selectedTool] && ownGrant && effectiveSetId && !dirty && !loading && !running
      && (selectedProvider !== 'openai' || (settings.externalSummaryEnabled && selectedTool === 'summary' && ownGrant.externalSummary && response.settings.externalEstimateCents != null && ownGrant.maxCents >= response.settings.externalEstimateCents)),
  )

  async function refresh() {
    const loaded = await getProviderSettings()
    setResponse(loaded)
    setSettings(loaded.settings)
  }

  async function saveSettings() {
    setSaving(true)
    setError('')
    setStatus('')
    try {
      const saved = await saveProviderSettings(settings)
      setSettings(saved)
      await refresh()
      setStatus('Provider settings saved.')
    } catch (cause) {
      setError(errorMessage(cause, 'Could not save provider settings.'))
    } finally {
      setSaving(false)
    }
  }

  async function saveGrant() {
    setSaving(true)
    setError('')
    setStatus('')
    try {
      await saveProviderGrant({ memberId: effectiveGrantMember, tool: grantTool, dataTypes: grantData, maxCents: grantMax, externalSummary: grantTool === 'summary' && grantExternal })
      await refresh()
      setStatus('Coach grant saved.')
    } catch (cause) {
      setError(errorMessage(cause, 'Could not save the coach grant.'))
    } finally {
      setSaving(false)
    }
  }

  async function revokeGrant(grant: ProviderGrant) {
    setError('')
    setStatus('')
    try {
      await revokeProviderGrant(grant.memberId, grant.tool)
      await refresh()
      setStatus('Coach grant revoked.')
    } catch (cause) {
      setError(errorMessage(cause, 'Could not revoke the coach grant.'))
    }
  }

  async function runCheck() {
    if (!canRun) return
    setRunning(true)
    setError('')
    setStatus('')
    setLastResult(null)
    try {
      if (selectedProvider === 'openai' && (!response?.settings.externalModel || response.settings.externalEstimateCents == null || !window.confirm(`Send anonymous rally and contact counts to OpenAI model ${response.settings.externalModel}? Maximum estimated charge: ${money(response.settings.externalEstimateCents)}.`))) return
      const result = await runProviderCheck({
        tool: selectedTool, setId: effectiveSetId, provider: selectedProvider,
        ...(selectedProvider === 'openai' ? { confirmedModel: response?.settings.externalModel, confirmedMaxCents: response?.settings.externalEstimateCents ?? undefined } : {}),
      })
      setLastResult(result)
      await refresh()
      setStatus(result.provider === 'simulated' ? 'Simulated check finished. The adapter made no network request.' : `External check finished with ${result.model}.`)
    } catch (cause) {
      setError(errorMessage(cause, 'The provider check failed. Check current permissions and budget limits.'))
    } finally {
      setRunning(false)
    }
  }

  function toggleData(kind: ProviderDataType, checked: boolean) {
    setSettings((current) => ({
      ...current,
      dataPermissions: { ...current.dataPermissions, [kind]: checked },
    }))
  }

  function toggleGrantData(kind: ProviderDataType, checked: boolean) {
    setGrantData((current) => checked ? [...new Set([...current, kind])] : current.filter((value) => value !== kind))
  }

  return <section className="provider-panel stack" aria-labelledby="provider-heading">
    <h2 id="provider-heading">Provider tools</h2>
    <p className="hint">Checks default to a local simulation. External OpenAI summaries send anonymous rally and contact counts only. They never send names or media.</p>
    {dirty ? <p className="banner" role="status">Save project edits before running a check. Checks use the saved project.</p> : null}
    {loading ? <p role="status">Loading provider settings…</p> : null}
    {error ? <p className="banner error" role="alert">{error}</p> : null}
    {status ? <p className="banner" role="status">{status}</p> : null}
    {!loading && response ? <>
      <fieldset className="provider-controls">
        <legend>Team settings</legend>
        <label className="provider-check"><input type="checkbox" aria-label="Enable simulated provider tools" checked={settings.enabled} disabled={!isAdmin || saving} onChange={(event) => setSettings({ ...settings, enabled: event.target.checked })} />Enable simulated provider tools</label>
        <label className="provider-check"><input type="checkbox" aria-label="Enable external OpenAI summaries" checked={settings.externalSummaryEnabled} disabled={!isAdmin || saving} onChange={(event) => setSettings({ ...settings, externalSummaryEnabled: event.target.checked })} />Enable external OpenAI summaries</label>
        <p className="hint">External summary model: {response.settings.externalModel}. Maximum estimated charge per check: {money(response.settings.externalEstimateCents)}. An operator must configure a server side key reference for this club.</p>
        <div className="provider-grid">
          <div>
            <h3>Tools</h3>
            {(Object.keys(TOOL_LABELS) as ProviderTool[]).map((tool) => <label className="provider-check" key={tool}>
              <input type="checkbox" aria-label={TOOL_LABELS[tool]} checked={settings.tools[tool]} disabled={!isAdmin || saving} onChange={(event) => setSettings({ ...settings, tools: { ...settings.tools, [tool]: event.target.checked } })} />
              {TOOL_LABELS[tool]}
            </label>)}
          </div>
          <div>
            <h3>Data permissions</h3>
            {(Object.keys(DATA_LABELS) as ProviderDataType[]).map((kind) => <label className="provider-check" key={kind}>
              <input type="checkbox" aria-label={DATA_LABELS[kind]} checked={settings.dataPermissions[kind]} disabled={!isAdmin || saving} onChange={(event) => toggleData(kind, event.target.checked)} />
              {DATA_LABELS[kind]}
            </label>)}
          </div>
        </div>
        <div className="provider-budget-grid">
          {([
            ['matchBudgetCents', 'Match limit'],
            ['tournamentBudgetCents', 'Tournament limit'],
            ['monthlyBudgetCents', 'Monthly limit'],
          ] as const).map(([key, label]) => <label className="field" key={key}>{label} in cents
            <input type="number" min="0" step="1" value={settings[key]} disabled={!isAdmin || saving} onChange={(event) => setSettings({ ...settings, [key]: Math.max(0, Math.floor(Number(event.target.value) || 0)) })} />
          </label>)}
        </div>
        {isAdmin ? <button type="button" className="primary" disabled={saving} onClick={() => void saveSettings()}>{saving ? 'Saving…' : 'Save provider settings'}</button> : <p className="hint">An administrator controls provider settings and spending limits.</p>}
        <p className="hint">Limits use integer cents. Sets in this project share the current match and tournament limits. All limits start at $0.00.</p>
      </fieldset>

      {isAdmin ? <fieldset className="provider-controls">
        <legend>Coach grants</legend>
        <div className="provider-grid">
          <label className="field">Coach
            <select aria-label="Coach to grant" value={effectiveGrantMember} onChange={(event) => { setGrantMember(event.target.value); setGrantExternalOverride(null) }}>
              {coaches.map((coach) => <option key={coach.id} value={coach.id}>{coach.name}</option>)}
            </select>
          </label>
          <label className="field">Tool
            <select aria-label="Granted tool" value={grantTool} onChange={(event) => { const tool = event.target.value as ProviderTool; setGrantTool(tool); setGrantData(TOOL_DATA[tool].slice(0, 1)); setGrantExternalOverride(null) }}>
              {(Object.keys(TOOL_LABELS) as ProviderTool[]).map((tool) => <option key={tool} value={tool}>{TOOL_LABELS[tool]}</option>)}
            </select>
          </label>
          <label className="field">Maximum grant in cents<input aria-label="Grant maximum in cents" type="number" min="0" max="100000" step="1" value={grantMax} onChange={(event) => setGrantMax(Math.max(0, Math.floor(Number(event.target.value) || 0)))} /></label>
        </div>
        <div>
          <h3>Allowed data types</h3>
          {TOOL_DATA[grantTool].map((kind) => <label className="provider-check" key={kind}>
            <input type="checkbox" aria-label={`Grant ${DATA_LABELS[kind]}`} checked={grantData.includes(kind)} onChange={(event) => toggleGrantData(kind, event.target.checked)} />{DATA_LABELS[kind]}
          </label>)}
        </div>
        {grantTool === 'summary' ? <label className="provider-check"><input type="checkbox" aria-label="Grant external summary access" checked={grantExternal} onChange={(event) => setGrantExternalOverride(event.target.checked)} />Grant external summary access</label> : null}
        <button type="button" disabled={saving || !effectiveGrantMember || grantData.length === 0} onClick={() => void saveGrant()}>{saving ? 'Saving…' : 'Save coach grant'}</button>
        {coaches.length === 0 ? <p>No active coaches can receive a grant.</p> : null}
        <h3>Current grants</h3>
        <div className="provider-table-wrap"><table><thead><tr><th scope="col">Coach</th><th scope="col">Tool</th><th scope="col">Data types</th><th scope="col">Maximum</th><th scope="col">Action</th></tr></thead><tbody>
          {response.grants.map((grant) => <tr key={`${grant.memberId}-${grant.tool}`}><td>{members.find((member) => member.id === grant.memberId)?.name ?? grant.memberId}</td><td>{TOOL_LABELS[grant.tool]}</td><td>{grant.dataTypes.map((kind) => DATA_LABELS[kind]).join(', ')}{grant.externalSummary ? ' · external OpenAI summary' : ''}</td><td>{money(grant.maxCents)}</td><td><button type="button" onClick={() => void revokeGrant(grant)}>Revoke</button></td></tr>)}
          {response.grants.length === 0 ? <tr><td colSpan={5}>No coach grants.</td></tr> : null}
        </tbody></table></div>
      </fieldset> : null}

      {session.user?.role === 'coach' ? <fieldset className="provider-controls">
        <legend>Run a provider check</legend>
        <div className="provider-grid">
          <label className="field">Tool
            <select aria-label="Provider check tool" value={selectedTool} onChange={(event) => setSelectedTool(event.target.value as ProviderTool)}>
              {(Object.keys(TOOL_LABELS) as ProviderTool[]).map((tool) => <option key={tool} value={tool}>{TOOL_LABELS[tool]}</option>)}
            </select>
          </label>
          <label className="field">Provider
            <select aria-label="Provider" value={selectedProvider} onChange={(event) => setSelectedProvider(event.target.value as 'simulated' | 'openai')}>
              <option value="simulated">Local simulation</option>
              <option value="openai" disabled={!settings.externalSummaryEnabled || !ownGrant?.externalSummary || response.settings.externalEstimateCents == null}>OpenAI external summary</option>
            </select>
          </label>
          <label className="field">Set
            <select aria-label="Provider check set" value={effectiveSetId} onChange={(event) => setSelectedSet(event.target.value)}>
              {sets.map((set) => <option key={set.id} value={set.id}>{set.name}</option>)}
            </select>
          </label>
        </div>
        {!ownGrant ? <p className="hint">An administrator must grant your account this tool and its data permissions.</p> : null}
        <button type="button" className="primary" disabled={!canRun || (selectedProvider === 'openai' && selectedTool !== 'summary')} onClick={() => void runCheck()}>{running ? 'Running check…' : selectedProvider === 'openai' ? 'Review and run external check' : 'Run simulated check'}</button>
        {lastResult ? <p className="provider-result" role="status">{lastResult.result} Provider {lastResult.provider}{lastResult.model ? `, model ${lastResult.model}` : ''}. Reserved {money(lastResult.reservedCents)}. {lastResult.provider === 'simulated' ? `Simulated use ${money(lastResult.receipt.actualCents)}.` : `Charged ${money(lastResult.receipt.actualCents)}.`}</p> : null}
      </fieldset> : <p className="hint">Only an explicitly granted coach can run provider checks.</p>}

      <h3>Usage receipts</h3>
      <div className="provider-table-wrap"><table><thead><tr><th scope="col">Time</th><th scope="col">Tool</th><th scope="col">Set</th><th scope="col">State</th><th scope="col">Reserved</th><th scope="col">Charge</th><th scope="col">Provider</th></tr></thead><tbody>
        {response.receipts.map((receipt) => <tr key={receipt.id}><td>{new Date(receipt.createdAt).toLocaleString()}</td><td>{TOOL_LABELS[receipt.tool]}</td><td>{sets.find((set) => set.id === receipt.setId)?.name ?? receipt.setId}</td><td>{receipt.state}</td><td>{money(receipt.reservedCents)}</td><td>{money(receipt.actualCents)}</td><td>{receipt.receipt?.provider ?? 'simulated'}</td></tr>)}
        {response.receipts.length === 0 ? <tr><td colSpan={7}>No provider checks yet.</td></tr> : null}
      </tbody></table></div>
    </> : null}
  </section>
}
