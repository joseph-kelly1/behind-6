import type { SkipReason } from '../domain/bulkReview.ts'
import type { ReviewFilter } from '../domain/bulkReview.ts'
import type { Winner } from '../schema.ts'

type Props = {
  filter: ReviewFilter
  selectedCount: number
  visibleCount: number
  skipped: SkipReason[]
  canEdit: boolean
  homeName: string
  awayName: string
  onFilter: (filter: ReviewFilter) => void
  onSelectVisible: () => void
  onClear: () => void
  onConfirm: () => void
  onUnconfirm: () => void
  onCorrect: (winner: Winner) => void
}

export function BulkReviewPanel({
  filter,
  selectedCount,
  visibleCount,
  skipped,
  canEdit,
  homeName,
  awayName,
  onFilter,
  onSelectVisible,
  onClear,
  onConfirm,
  onUnconfirm,
  onCorrect,
}: Props) {
  return (
    <div className="stack bulk-review">
      <strong>Bulk review</strong>
      <label className="field">
        Show rallies
        <select
          aria-label="Review filter"
          value={filter}
          onChange={(event) => {
            const value = event.target.value
            onFilter(value === 'needs-review' || value === 'disputed' ? value : 'all')
          }}
        >
          <option value="all">All rallies</option>
          <option value="needs-review">Needs review</option>
          <option value="disputed">Disputed</option>
        </select>
      </label>
      <p className="hint">
        {visibleCount} shown · {selectedCount} selected. Confirm only uses rallies that already have a winner.
      </p>
      <div className="row">
        <button onClick={onSelectVisible} disabled={visibleCount === 0}>
          Select shown
        </button>
        <button onClick={onClear} disabled={selectedCount === 0}>
          Clear selection
        </button>
      </div>
      <div className="row">
        <button className="primary" onClick={onConfirm} disabled={!canEdit || selectedCount === 0}>
          Confirm selected
        </button>
        <button onClick={onUnconfirm} disabled={!canEdit || selectedCount === 0}>
          Unconfirm selected
        </button>
      </div>
      <div className="row">
        <button onClick={() => onCorrect('home')} disabled={!canEdit || selectedCount === 0}>
          Correct to {homeName}
        </button>
        <button onClick={() => onCorrect('away')} disabled={!canEdit || selectedCount === 0}>
          Correct to {awayName}
        </button>
        <button onClick={() => onCorrect('replay')} disabled={!canEdit || selectedCount === 0}>
          Correct to replay
        </button>
      </div>
      {skipped.length > 0 ? (
        <div className="banner error skipped-list" role="status">
          <strong>Skipped records</strong>
          {skipped.map((item, index) => (
            <p key={`${item.rallyId}-${index}`}>
              {item.rallyId ? `${item.rallyId}: ` : ''}
              {item.reason}
            </p>
          ))}
        </div>
      ) : null}
    </div>
  )
}
