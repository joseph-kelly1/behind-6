import { useCallback, useEffect, useRef, useState } from 'react'
import { clipSources, countLabel, DEFAULT_PADDING, MAX_PADDING, paddingProblem, type ClipMode } from '../domain/exports.ts'
import type { RallyMatch } from '../domain/filters.ts'
import { cancelJob, deleteReel, errorText, getLibrary, getReelJobs, queueReel, type Job, type LibraryReel } from '../exports.ts'

const POLL_MS = 1000
const SHOWN_JOBS = 5

type Props = {
  setId: string
  matches: RallyMatch[]
  reelName: string
  revision: number
  dirty: boolean
}

export function ExportsPanel({ setId, matches, reelName, revision, dirty }: Props) {
  const [mode, setMode] = useState<ClipMode>('rally')
  const [before, setBefore] = useState(String(DEFAULT_PADDING.rally.before))
  const [after, setAfter] = useState(String(DEFAULT_PADDING.rally.after))
  const [jobs, setJobs] = useState<Job[]>([])
  const [reels, setReels] = useState<LibraryReel[] | null>(null)
  const heading = useRef<HTMLHeadingElement | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [note, setNote] = useState('')
  const [tick, setTick] = useState(0)

  const refresh = useCallback(() => setTick((value) => value + 1), [])
  const working = jobs.some((job) => job.status === 'queued' || job.status === 'running')
  const sources = clipSources(matches, mode)
  const problem = paddingProblem(mode, before, after)

  useEffect(() => {
    let cancelled = false
    let timer: number | undefined
    void (async () => {
      try {
        // Jobs first: a job that reads as done already has its reel in the library.
        const nextJobs = await getReelJobs()
        const nextReels = await getLibrary()
        if (cancelled) return
        setJobs(nextJobs)
        setReels(nextReels)
        if (nextJobs.some((job) => job.status === 'queued' || job.status === 'running')) {
          timer = window.setTimeout(refresh, POLL_MS)
        }
      } catch (caught) {
        if (cancelled) return
        setError(errorText(caught, 'The export library needs the local server.'))
        if (working) timer = window.setTimeout(refresh, POLL_MS * 3)
      }
    })()
    return () => {
      cancelled = true
      window.clearTimeout(timer)
    }
  }, [tick, revision, refresh, working])

  async function act(action: () => Promise<string | void>) {
    setError(null)
    setNote('')
    try {
      setNote((await action()) ?? '')
    } catch (caught) {
      setError(errorText(caught, 'That did not work. Check that the local server is running.'))
    }
    refresh()
  }

  function chooseMode(next: ClipMode) {
    setMode(next)
    setBefore(String(DEFAULT_PADDING[next].before))
    setAfter(String(DEFAULT_PADDING[next].after))
  }

  const openJobs = jobs.filter((job) => job.status !== 'done').slice(0, SHOWN_JOBS)

  return (
    <section className="stack" aria-label="Export library">
      <h2 ref={heading} tabIndex={-1}>Export library</h2>
      <p className="hint">Reels render in the background from the saved project. You can keep working.</p>
      <div className="grid-2">
        <label className="field">Clip mode
          <select value={mode} onChange={(event) => chooseMode(event.target.value === 'contact' ? 'contact' : 'rally')}>
            <option value="rally">Full rally</option>
            <option value="contact">Each contact</option>
          </select>
        </label>
        <label className="field">Seconds before
          <input type="number" min={0} max={MAX_PADDING} step={0.5} value={before} onChange={(event) => setBefore(event.target.value)} />
        </label>
        <label className="field">Seconds after
          <input type="number" min={0} max={MAX_PADDING} step={0.5} value={after} onChange={(event) => setAfter(event.target.value)} />
        </label>
      </div>
      <div className="row">
        <button
          disabled={dirty || sources.length === 0 || problem !== null}
          onClick={() => void act(async () => {
            const job = await queueReel({
              kind: 'reel',
              setId,
              mode,
              sources,
              before: Number(before),
              after: Number(after),
              name: `${reelName}, ${countLabel(sources.length, mode)}`.slice(0, 80),
            })
            return job.status === 'done' ? 'This reel is already in the library.' : 'Reel queued.'
          })}
        >
          Queue reel
        </button>
        <span className="hint">
          {problem ?? (dirty ? 'Waiting for your edits to save.' : `${countLabel(sources.length, mode)} selected by the filter.`)}
        </span>
      </div>
      {error ? <p className="banner error" role="alert">{error}</p> : null}
      {note ? <p className="hint" role="status">{note}</p> : null}
      {openJobs.map((job) => (
        <div key={job.id} className="row">
          <span>{job.request.name}</span>
          {job.status === 'running' ? (
            <>
              <progress max={1} value={job.progress} aria-label={`Progress of ${job.request.name}`} />
              <span>{job.cancelRequested ? 'Cancelling' : `${Math.round(job.progress * 100)}%`}</span>
            </>
          ) : (
            <span>{job.status === 'queued' ? 'Waiting' : job.status === 'failed' ? `Failed. ${job.error ?? ''}` : 'Cancelled'}</span>
          )}
          {job.status === 'queued' || job.status === 'running' ? (
            <button disabled={job.cancelRequested} onClick={() => void act(() => cancelJob(job.id))}>Cancel</button>
          ) : (
            <button onClick={() => void act(async () => { await queueReel(job.request) })}>Retry</button>
          )}
        </div>
      ))}
      {reels === null && !error ? <p className="hint" role="status">Loading reels…</p> : null}
      {reels?.length === 0 ? <p className="hint">No reels yet.</p> : null}
      {reels?.map((reel) => (
        <div key={reel.reelId} className="row" data-testid="library-reel">
          <span>{reel.name}</span>
          {reel.mode ? <span className="hint">{reel.before}s before, {reel.after}s after</span> : null}
          {reel.outOfDate ? <strong>Out of date</strong> : null}
          {reel.note ? <span className="hint">{reel.note}</span> : null}
          <a href={reel.url} download="reel.mp4">Save MP4</a>
          {reel.canRebuild ? (
            <button onClick={() => void act(async () => {
              const job = await queueReel({ kind: 'reel', rebuildOf: reel.reelId })
              return job.skipped ? `Rebuild queued. ${job.skipped} removed sources are left out.` : 'Rebuild queued.'
            })}>Rebuild</button>
          ) : null}
          {reel.canDelete ? (
            <button onClick={() => {
              if (window.confirm(`Delete "${reel.name}"? The match film stays.`)) void act(async () => { await deleteReel(reel.reelId); heading.current?.focus() })
            }}>Delete</button>
          ) : null}
        </div>
      ))}
    </section>
  )
}
