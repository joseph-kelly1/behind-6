import type { HistoryRevision } from '../schema.ts'

type Props = {
  revisions: HistoryRevision[]
  available: boolean
  inspecting: number | null
  canRestore?: boolean
  onInspect: (revision: number) => void
  onRestore: (revision: number) => void
}

export function HistoryPanel({ revisions, available, inspecting, canRestore = true, onInspect, onRestore }: Props) {
  if (!available) {
    return <p className="hint">Edit history needs the local server. JSON export still keeps the current project.</p>
  }
  if (revisions.length === 0) {
    return <p className="hint">No saved revisions yet.</p>
  }
  return (
    <div className="stack">
      <h2>Edit history</h2>
      <p className="hint">Inspect an earlier save, then restore it as a new revision. Older snapshots stay available.</p>
      <div className="event-list">
        {revisions.map((item) => (
          <div key={item.revision} className="row">
            <button aria-current={inspecting === item.revision} onClick={() => onInspect(item.revision)}>
              Revision {item.revision} · {item.summary} · {item.createdAt}
            </button>
            <button onClick={() => onRestore(item.revision)} disabled={!canRestore}>Restore</button>
          </div>
        ))}
      </div>
    </div>
  )
}
