import { useEffect, useState } from 'react'
import { listFootage, type Film } from '../footage.ts'

type Props = {
  videoId: string
  player: boolean
  canRelink: boolean
  onRelink: (file: File) => void
}

/** Says why a set's film cannot play or be processed, and offers to relink it. */
export function FilmNotice({ videoId, player, canRelink, onRelink }: Props) {
  const [film, setFilm] = useState<Film | null>(null)

  useEffect(() => {
    let cancelled = false
    void listFootage()
      .then((films) => { if (!cancelled) setFilm(films.find((item) => item.videoId === videoId) ?? null) })
      .catch(() => { if (!cancelled) setFilm(null) })
    return () => { cancelled = true }
  }, [videoId])

  if (film?.videoId !== videoId) return null
  if (player && film.teamReview !== 'allowed') {
    return <p className="banner film-notice" role="status">Team review is not allowed for this film. Ask a coach or admin.</p>
  }
  if (film.missingOriginal) {
    return (
      <div className="banner film-notice" role="status">
        <p>The original film is missing. Your cuts and tags are kept.</p>
        {canRelink ? (
          <label className="field">Choose the original recording
            <input type="file" accept="video/*" onChange={(event) => { const file = event.target.files?.[0]; if (file) onRelink(file) }} />
          </label>
        ) : null}
      </div>
    )
  }
  if (film.missingPlayback) {
    return <p className="banner film-notice" role="status">The playback copy was deleted. An admin can rebuild it under Backup.</p>
  }
  return null
}
