import { useEffect, useState } from 'react'
import { sizeLabel } from '../domain/footage.ts'
import {
  deleteFootage, footageError, listFootage, previewDeletion, rebuildPlayback, saveFootage,
  type DeletionPreview, type DeletionScope, type Film, type FootageRecord, type Permission,
} from '../footage.ts'

const PERMISSION_LABELS: Record<Permission, string> = {
  allowed: 'Allowed',
  not_allowed: 'Not allowed',
  not_recorded: 'Not recorded',
}
const SCOPE_LABELS: Record<DeletionScope, string> = {
  playback: 'Delete playback copy',
  reels: 'Delete reels',
  film: 'Delete film',
}
const PERMISSION_FIELDS = [
  ['teamReview', 'Team review'],
  ['modelImprovement', 'Model improvement'],
  ['publicDemo', 'Public demo'],
] as const

export function FootagePanel({ admin, revision }: { admin: boolean; revision: number }) {
  const [films, setFilms] = useState<Film[]>([])
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [busy, setBusy] = useState(false)
  const [editing, setEditing] = useState<string | null>(null)
  const [pending, setPending] = useState<DeletionPreview | null>(null)

  const [tick, setTick] = useState(0)

  useEffect(() => {
    let cancelled = false
    listFootage()
      .then((next) => { if (!cancelled) setFilms(next) })
      .catch((caught: unknown) => { if (!cancelled) setError(footageError(caught, 'Film records need the local server.')) })
    return () => { cancelled = true }
  }, [tick, revision])

  async function act(action: () => Promise<string | void>) {
    setBusy(true)
    setError(null)
    setNote('')
    try {
      setNote((await action()) ?? '')
    } catch (caught) {
      setError(footageError(caught, 'That did not work. Check that the local server is running.'))
    }
    setTick((value) => value + 1)
    setBusy(false)
  }

  return (
    <section className="stack" aria-label="Film storage and permissions">
      <h2>Film storage and permissions</h2>
      <p className="hint">
        Nothing is deleted on its own. A keep-until date only marks a film as overdue. "Not recorded" counts as no.
        Model improvement and public demo have no feature yet, so the app only records them.
      </p>
      {error ? <p className="banner error" role="alert">{error}</p> : null}
      {note ? <p className="hint" role="status">{note}</p> : null}
      {films.map((film) => (
        <article key={film.videoId} className="stack" aria-label={film.name} data-testid="film">
          <div className="row">
            <strong>{film.name}</strong>
            {film.synthetic ? <span className="hint">Synthetic sample</span> : null}
            {film.daysOverdue ? <strong>{film.daysOverdue} days past keep-until</strong> : null}
            {film.missingOriginal ? <strong>Original missing. Relink it on its set in Review.</strong> : null}
            {film.missingPlayback && !film.missingOriginal ? <strong>Playback copy missing</strong> : null}
          </div>
          <span className="hint">
            Original {sizeLabel(film.originalBytes)}, playback {sizeLabel(film.playbackBytes)}.
            {' '}{film.sets.length ? `Used by ${film.sets.map((set) => set.name).join(', ')}.` : 'No set uses it.'}
            {' '}Reels: {film.reels.length}.
            {film.importedAt ? ` Imported ${film.importedAt.slice(0, 10)}.` : ''}
            {film.recordedOn ? ` Recorded ${film.recordedOn}.` : ''}
            {film.keepUntil ? ` Keep until ${film.keepUntil}.` : ''}
          </span>
          <span className="hint">
            {PERMISSION_FIELDS.map(([key, label]) => `${label}: ${PERMISSION_LABELS[film[key]].toLowerCase()}`).join('. ')}.
            {film.consentNote ? ` Agreed by: ${film.consentNote}` : ''}
          </span>
          {admin ? (
            <div className="row">
              {film.deletionPending ? (
                <button disabled={busy} onClick={() => void act(async () => { setPending(await previewDeletion(film.videoId, film.deletionPending!)) })}>
                  Finish deletion
                </button>
              ) : (
                <>
                  <button aria-expanded={editing === film.videoId} onClick={() => setEditing(editing === film.videoId ? null : film.videoId)}>Edit record</button>
                  {film.missingPlayback && !film.missingOriginal ? (
                    <button disabled={busy} onClick={() => void act(async () => { await rebuildPlayback(film.videoId); return 'Playback copy rebuilt.' })}>Rebuild playback</button>
                  ) : null}
                  {(['playback', 'reels', 'film'] as const).map((scope) => (
                    <button
                      key={scope}
                      disabled={busy || (scope === 'playback' && (film.missingPlayback || film.missingOriginal)) || (scope === 'reels' && film.reels.length === 0)}
                      onClick={() => void act(async () => { setPending(await previewDeletion(film.videoId, scope)) })}
                    >
                      {SCOPE_LABELS[scope]}
                    </button>
                  ))}
                </>
              )}
            </div>
          ) : null}
          {editing === film.videoId ? (
            <RecordForm film={film} busy={busy} onSave={(record) => void act(async () => {
              await saveFootage(film.videoId, record)
              setEditing(null)
              return 'Film record saved.'
            })} />
          ) : null}
          {pending?.videoId === film.videoId ? (
            <div className="stack" role="group" aria-label="Confirm deletion">
              <strong>{SCOPE_LABELS[pending.scope]}: {film.name}</strong>
              <span>{pending.files.length} files, {sizeLabel(pending.bytes)}{pending.jobs.length ? `. ${pending.jobs.length} background jobs will be cancelled` : ''}.</span>
              {pending.trackedRallies || pending.positionEntries ? (
                <span>Player positions for {pending.trackedRallies ?? 0} rallies and {pending.positionEntries ?? 0} manual entries will be deleted.</span>
              ) : null}
              <ul>
                {pending.files.map((file) => <li key={file.path}>{file.path} ({sizeLabel(file.bytes)})</li>)}
              </ul>
              <ul>
                {pending.stays.map((line) => <li key={line}>{line}</li>)}
              </ul>
              {pending.blocked ? <p className="banner error">{pending.blocked}</p> : null}
              <div className="row">
                <button className="primary" disabled={busy || pending.blocked !== null} onClick={() => void act(async () => {
                  const chosen = pending
                  setPending(null)
                  await deleteFootage(chosen)
                  return 'Deleted.'
                })}>Delete these files</button>
                <button onClick={() => setPending(null)}>Keep them</button>
              </div>
            </div>
          ) : null}
        </article>
      ))}
    </section>
  )
}

function RecordForm({ film, busy, onSave }: { film: Film; busy: boolean; onSave: (record: Partial<FootageRecord>) => void }) {
  const [record, setRecord] = useState<FootageRecord>({
    name: film.name,
    recordedOn: film.recordedOn,
    teamReview: film.teamReview,
    modelImprovement: film.modelImprovement,
    publicDemo: film.publicDemo,
    consentNote: film.consentNote ?? '',
    keepUntil: film.keepUntil,
  })
  const set = (changes: Partial<FootageRecord>) => setRecord((current) => ({ ...current, ...changes }))

  return (
    <form className="stack" onSubmit={(event) => { event.preventDefault(); onSave(record) }}>
      <div className="grid-2">
        <label className="field">Display name
          <input required maxLength={80} value={record.name} onChange={(event) => set({ name: event.target.value })} />
        </label>
        <label className="field">Recorded on
          <input type="date" value={record.recordedOn ?? ''} onChange={(event) => set({ recordedOn: event.target.value || null })} />
        </label>
        <label className="field">Keep until
          <input type="date" value={record.keepUntil ?? ''} onChange={(event) => set({ keepUntil: event.target.value || null })} />
        </label>
        {PERMISSION_FIELDS.map(([key, label]) => (
          <label key={key} className="field">{label}
            <select value={record[key]} onChange={(event) => set({ [key]: event.target.value as Permission })}>
              {Object.entries(PERMISSION_LABELS).map(([value, text]) => <option key={value} value={value}>{text}</option>)}
            </select>
          </label>
        ))}
        <label className="field">Who agreed
          <input maxLength={500} value={record.consentNote} onChange={(event) => set({ consentNote: event.target.value })} />
        </label>
      </div>
      <p className="hint">Players can watch this film and its reels only while team review is allowed.</p>
      <div className="row"><button type="submit" disabled={busy}>Save record</button></div>
    </form>
  )
}
