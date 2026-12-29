import { useEffect, useMemo, useRef, useState } from 'react'
import {
  ApiError,
  backupUrl,
  createClub,
  createMember,
  deletePlaylist,
  downloadApiFile,
  exportCsvUrl,
  getClubs,
  getCorrections,
  getHistory,
  getHistoryRevision,
  getMatchReport,
  getMembers,
  getPlaylists,
  getProject,
  getReport,
  getSession,
  getTiming,
  loginClub,
  logoutClub,
  patchCorrection,
  patchMember,
  patchPolicy,
  postCorrection,
  postPlaylist,
  postReel,
  postRestore,
  postSuggestions,
  postVideo,
  putProject,
  setupClub,
  transferClub,
  videoUrl,
} from './api.ts'
import {
  canAdmin,
  canBackup,
  canEditProject,
  canExport,
  canReviewCorrections,
  canSavePlaylist,
  canSuggestCorrection,
  canUpload,
  LOCAL_SESSION,
  needsClubLogin,
} from './domain/access.ts'
import { resolvedEnd, type CourtView } from './domain/court.ts'
import { DEFAULT_COURT, type CourtSelection } from './domain/courtReport.ts'
import { matchingRallies, saveFilter, uniqueRallyIntervals, type FilterCriteria } from './domain/filters.ts'
import { matchStats, type MatchStats } from './domain/matchStats.ts'
import {
  addContact,
  addSetChange,
  blankSet,
  canComplete,
  findSet,
  formatPlayer,
  playerLabel,
  relinkVideo,
  replaceSet,
  scoreCheck,
  teamOf,
  updateContact,
  updateRally,
} from './domain/project.ts'
import { scoreSet } from './domain/score.ts'
import { formatHitting, hittingPercentage, teamPointsConceded, verifiedStats } from './domain/stats.ts'
import {
  confirmSelected,
  correctSelected,
  unconfirmSelected,
  visibleRallies,
  type ReviewFilter,
  type SkipReason,
} from './domain/bulkReview.ts'
import { applySuggestions, insertRally, mergeWithNext, rallyAtTime, splitRally, trimRally } from './domain/timeline.ts'
import { contactClip, rallyClip } from './domain/clip.ts'
import { clampTime, stepTime } from './domain/video.ts'
import { newId } from './ids.ts'
import { clearPrivateCache, downloadText, exportProjectJson, loadLocalProject, loadLocalTimes, restoreProjectJson, saveLocalProject, saveLocalTimes, stampRevision } from './persist.ts'
import { cloneSample } from './sample.ts'
import type { ClubSummary, Correction, HistoryRevision, MatchReport, MatchSet, Member, Playlist, Policy, Project, Rally, Report, Session, Side, Skill } from './schema.ts'
import { BulkReviewPanel } from './ui/BulkReviewPanel.tsx'
import { ExportsPanel } from './ui/ExportsPanel.tsx'
import { carryRestriction } from './footage.ts'
import { FilmNotice } from './ui/FilmNotice.tsx'
import { FootagePanel } from './ui/FootagePanel.tsx'
import { ClubAdminPanel, ClubLoginScreen, ClubSetupPanel } from './ui/ClubScreens.tsx'
import { courtClickPatch } from './domain/calibration.ts'
import { CalibrationOverlay } from './ui/CalibrationOverlay.tsx'
import { CalibrationPanel } from './ui/CalibrationPanel.tsx'
import { useCalibration } from './ui/useCalibration.ts'
import { useClip } from './ui/useClip.ts'
import { SetterSlots } from './ui/SetterSlots.tsx'
import type { OpenTarget } from './ui/CourtDiagram.tsx'
import { CourtCriteriaNote } from './ui/CourtFilters.tsx'
import { CourtReport } from './ui/CourtReport.tsx'
import { HistoryPanel } from './ui/HistoryPanel.tsx'
import { localOrRemoteStats, MatchStatsPanel } from './ui/MatchStatsPanel.tsx'
import { ruleWarnings } from './domain/rules.ts'
import { RulesPanel, RuleWarnings } from './ui/RulesPanel.tsx'
import { SkillEditor } from './ui/SkillEditor.tsx'
import { PositionsPanel } from './ui/PositionsPanel.tsx'
import { TrackingPanel } from './ui/TrackingPanel.tsx'
import { ProviderPanel } from './ui/ProviderPanel.tsx'
import { SeasonPanel } from './ui/SeasonPanel.tsx'

type View = 'review' | 'court' | 'report' | 'team' | 'backup' | 'tracking' | 'providers' | 'season'
type Source = 'api' | 'local'

const VIEW_LABELS: Record<View, string> = {
  review: 'Review',
  court: 'Court',
  report: 'Report',
  team: 'Team',
  backup: 'Backup',
  tracking: 'Tracking',
  providers: 'Providers',
  season: 'Season',
}

const SKILLS: Skill[] = ['serve', 'reception', 'set', 'attack', 'block', 'dig']
const OUTCOMES = ['play', 'kill', 'error', 'ace', 'dig', 'block']

function isTypingTarget(target: EventTarget | null): boolean {
  if (!(target instanceof HTMLElement)) {
    return false
  }
  return target.tagName === 'INPUT' || target.tagName === 'TEXTAREA' || target.tagName === 'SELECT' || target.isContentEditable
}

function sideName(project: Project, side: string): string {
  if (side === 'home') return project.home.name
  if (side === 'away') return project.away.name
  return side
}

function isControlTarget(target: EventTarget | null): boolean {
  return target instanceof Element && target.matches('button, a[href], summary, select, input, textarea, [role=button]')
}

export default function App() {
  const [project, setProject] = useState<Project | null>(null)
  const [source, setSource] = useState<Source>('local')
  const [view, setView] = useState<View>('review')
  const [setId, setSetId] = useState('')
  const [rallyId, setRallyId] = useState<string | null>(null)
  const [contactId, setContactId] = useState<string | null>(null)
  const [playhead, setPlayhead] = useState(0)
  const [playing, setPlaying] = useState(false)
  const [courtView, setCourtView] = useState<CourtView>('team')
  const [court, setCourt] = useState<CourtSelection>(DEFAULT_COURT)
  const [editCourt, setEditCourt] = useState(false)
  const [placeEnd, setPlaceEnd] = useState(false)
  const [undo, setUndo] = useState<Project[]>([])
  const [dirty, setDirty] = useState(false)
  const [status, setStatus] = useState('Loading sample')
  const [saveNote, setSaveNote] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [conflict, setConflict] = useState<Project | null>(null)
  const [timesByVideo, setTimesByVideo] = useState<Record<string, number[]>>({})
  const [corners, setCorners] = useState<Array<[number, number]>>([])
  const [calibrating, setCalibrating] = useState(false)
  const [criteria, setCriteria] = useState<FilterCriteria>({ confirmedOnly: true, skill: 'attack' })
  const [filterName, setFilterName] = useState('Harbor kills')
  const [expectedHome, setExpectedHome] = useState('')
  const [expectedAway, setExpectedAway] = useState('')
  const [report, setReport] = useState<Report | null>(null)
  const [matchReport, setMatchReport] = useState<MatchReport | null>(null)
  const [reportScope, setReportScope] = useState<'set' | 'match'>('set')
  const [rotationTeam, setRotationTeam] = useState<Side>('home')
  const [rotationFilter, setRotationFilter] = useState<number | ''>('')
  const [historyRows, setHistoryRows] = useState<HistoryRevision[]>([])
  const [historyAvailable, setHistoryAvailable] = useState(false)
  const [inspecting, setInspecting] = useState<number | null>(null)
  const [reelLinks, setReelLinks] = useState<{ url: string; manifestUrl: string } | null>(null)
  const [modelsOn, setModelsOn] = useState(true)
  const [suggestionsLocal, setSuggestionsLocal] = useState(true)
  const [cutPadding, setCutPadding] = useState('0')
  const [reviewFilter, setReviewFilter] = useState<ReviewFilter>('all')
  const [selectedRallyIds, setSelectedRallyIds] = useState<string[]>([])
  const [batchSkipped, setBatchSkipped] = useState<SkipReason[]>([])
  const [lineupTeam, setLineupTeam] = useState<Side>('home')
  const [lineupKind, setLineupKind] = useState<'substitution' | 'libero' | 'return'>('substitution')
  const [lineupSlot, setLineupSlot] = useState(1)
  const [lineupPlayer, setLineupPlayer] = useState('')
  const [session, setSession] = useState<Session>(LOCAL_SESSION)
  const [clubs, setClubs] = useState<ClubSummary[]>([])
  const [members, setMembers] = useState<Member[]>([])
  const [playlists, setPlaylists] = useState<Playlist[]>([])
  const [corrections, setCorrections] = useState<Correction[]>([])
  const [correctionNote, setCorrectionNote] = useState('')
  const [includeMedia, setIncludeMedia] = useState(false)
  const [restoreReady, setRestoreReady] = useState(false)
  const [loginError, setLoginError] = useState<string | null>(null)
  const videoRef = useRef<HTMLVideoElement | null>(null)
  const saveTimer = useRef<number | null>(null)
  const projectRef = useRef<Project | null>(null)
  const sourceRef = useRef<Source>('local')
  const timesRef = useRef<Record<string, number[]>>({})
  const revisionRef = useRef(1)
  const saveGeneration = useRef(0)
  const saving = useRef(false)
  const pendingSeek = useRef<number | null>(null)
  const filmRef = useRef<HTMLDivElement | null>(null)
  const showFilm = useRef(false)
  const clip = useClip(videoRef, setPlaying)
  const sessionRef = useRef<Session>(LOCAL_SESSION)
  const dirtyRef = useRef(false)
  dirtyRef.current = dirty
  projectRef.current = project
  sourceRef.current = source
  timesRef.current = timesByVideo
  sessionRef.current = session
  const canEdit = canEditProject(session)
  const uploadAllowed = canUpload(session)
  const exportAllowed = canExport(session)
  const adminAllowed = canAdmin(session)
  const detectionEnabled = modelsOn && session.policy.ballDetection
  const suggestionsEnabled = modelsOn && suggestionsLocal && session.policy.rallySuggestions

  const currentSet = project ? findSet(project, setId) ?? project.sets[0] ?? null : null
  const currentRally = currentSet?.rallies.find((rally) => rally.id === rallyId) ?? (currentSet ? rallyAtTime(currentSet, playhead) : null)
  const currentContact = currentRally?.contacts.find((contact) => contact.id === contactId) ?? null
  const scored = currentSet ? scoreSet(currentSet) : null
  const times = currentSet?.videoId ? timesByVideo[currentSet.videoId] ?? [] : []
  const calibration = useCalibration({
    set: currentSet,
    rally: currentRally,
    contact: currentContact,
    time: playhead,
    canEdit,
    videoRef,
    corners,
    setCorners,
    marking: calibrating,
    setMarking: setCalibrating,
    onChange: mutateSet,
    onStatus: setStatus,
    onError: setError,
  })

  useEffect(() => {
    let cancelled = false
    ;(async () => {
      let nextSession = LOCAL_SESSION
      try {
        nextSession = await getSession()
      } catch {
        nextSession = LOCAL_SESSION
      }
      if (cancelled) return
      setSession(nextSession)
      sessionRef.current = nextSession
      if (needsClubLogin(nextSession)) {
        clearPrivateCache()
        setProject(null)
        setTimesByVideo({})
        try {
          setClubs(await getClubs())
        } catch {
          setClubs([])
        }
        setStatus('Sign in to open club film')
        return
      }
      if (nextSession.mode === 'local') {
        setTimesByVideo(loadLocalTimes())
      }
      try {
        const remote = await getProject()
        if (cancelled) return
        setProject(remote)
        revisionRef.current = remote.revision
        setSource('api')
        setSetId(remote.sets[0]?.id ?? '')
        setStatus(nextSession.mode === 'club' ? `Loaded ${nextSession.club?.name ?? 'club'} film` : 'Loaded from the local server')
      } catch (caught) {
        if (caught instanceof ApiError && (caught.status === 401 || caught.status === 403)) {
          if (nextSession.mode === 'club') {
            clearPrivateCache()
            setProject(null)
            setSession({ ...nextSession, user: null, club: null, owner: false })
            setStatus('Sign in to open club film')
            return
          }
        }
        if (nextSession.mode === 'club') {
          setError('Could not load the club project.')
          return
        }
        const local = loadLocalProject() ?? cloneSample()
        if (cancelled) return
        setProject(local)
        revisionRef.current = local.revision
        setSource('local')
        setSetId(local.sets[0]?.id ?? '')
        setStatus('Local sample ready. Start the server to import film and save on disk.')
      }
    })()
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (!project || !dirty || conflict) {
      return
    }
    if (saveTimer.current) {
      window.clearTimeout(saveTimer.current)
    }
    saveTimer.current = window.setTimeout(() => {
      void persistLatest()
    }, 350)
    return () => {
      if (saveTimer.current) {
        window.clearTimeout(saveTimer.current)
      }
    }
  }, [project, dirty, conflict])

  useEffect(() => {
    if (!currentSet || source !== 'api') {
      setReport(null)
      return
    }
    let cancelled = false
    getReport(currentSet.id)
      .then((next) => {
        if (!cancelled) setReport(next)
      })
      .catch(() => {
        if (!cancelled) setReport(null)
      })
    getMatchReport({
      setId: reportScope === 'set' ? currentSet.id : undefined,
      rotationTeam,
      rotation: rotationFilter === '' ? undefined : rotationFilter,
    })
      .then((next) => {
        if (!cancelled) setMatchReport(next)
      })
      .catch(() => {
        if (!cancelled) setMatchReport(null)
      })
    return () => {
      cancelled = true
    }
  }, [currentSet, source, project?.revision, reportScope, rotationTeam, rotationFilter])

  useEffect(() => {
    const video = videoRef.current
    if (!video) return
    if (playing) {
      video.play()?.catch((reason: unknown) => {
        if (!(reason instanceof DOMException) || reason.name !== 'NotAllowedError') return
        clip.cancel()
        setPlaying(false)
        setStatus('The browser blocked playback. Press Play to watch.')
      })
    } else {
      video.pause()
    }
  }, [playing, currentSet?.videoId, view])

  useEffect(() => {
    if (view === 'review') {
      applyVideoSeek()
      if (showFilm.current) {
        showFilm.current = false
        filmRef.current?.scrollIntoView?.({ block: 'nearest' })
        filmRef.current?.focus({ preventScroll: true })
      }
      return
    }
    clip.cancel()
    setPlaying(false)
  }, [view, currentSet?.videoId])

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (view === 'tracking' || view === 'providers' || view === 'season' || !project || !currentSet || isTypingTarget(event.target)) {
        return
      }
      if (view === 'court' && (event.key === ' ' || event.key === 'Enter')) {
        return
      }
      if ((event.key === ' ' || event.key === 'Enter') && isControlTarget(event.target)) {
        return
      }
      if (event.key === ' ' || event.key === 'k') {
        event.preventDefault()
        togglePlay()
      } else if (event.key === 'ArrowLeft' || event.key === ',') {
        event.preventDefault()
        step(-1)
      } else if (event.key === 'ArrowRight' || event.key === '.') {
        event.preventDefault()
        step(1)
      } else if (!canEditProject(sessionRef.current)) {
        return
      } else if (event.key === '1' || event.key === 'h') {
        markWinner('home')
      } else if (event.key === '2' || event.key === 'a') {
        markWinner('away')
      } else if (event.key === '3' || event.key === 'r') {
        markWinner('replay')
      } else if (event.key === 'Enter') {
        confirmRally()
      } else if ((event.key === 'z' || event.key === 'Z') && (event.metaKey || event.ctrlKey || !event.shiftKey)) {
        event.preventDefault()
        undoLast()
      } else if (event.key === 'i') {
        mutateSet(insertRally(currentSet, playhead))
      } else if (event.key === 's' && currentRally) {
        mutateSet(splitRally(currentSet, currentRally.id, playhead))
      } else if (event.key === 'm' && currentRally) {
        mutateSet(mergeWithNext(currentSet, currentRally.id))
      } else if (event.key === '[' && currentRally) {
        mutateSet(trimRally(currentSet, currentRally.id, playhead, currentRally.end))
      } else if (event.key === ']' && currentRally) {
        mutateSet(trimRally(currentSet, currentRally.id, currentRally.start, playhead))
      }
    }
    window.addEventListener('keydown', onKey)
    return () => window.removeEventListener('keydown', onKey)
  })

  const localStats = useMemo(() => (project && currentSet ? verifiedStats(project, currentSet.id) : []), [project, currentSet])
  const stats = localStats
  const localMatchStats = useMemo(
    () =>
      project
        ? matchStats(project, {
            setId: reportScope === 'set' ? currentSet?.id : undefined,
            rotationTeam,
            rotation: rotationFilter === '' ? undefined : rotationFilter,
          })
        : null,
    [project, currentSet, reportScope, rotationTeam, rotationFilter],
  )
  const reportStats: MatchStats | null = project && localMatchStats
    ? localOrRemoteStats(
        project,
        matchReport?.stats
          ? ({
              ...localMatchStats,
              ...matchReport.stats,
              players: (matchReport.stats.players as MatchStats['players']) ?? localMatchStats.players,
              teams: (matchReport.stats.teams as MatchStats['teams']) ?? localMatchStats.teams,
              rotationRows: (matchReport.stats.rotationRows as MatchStats['rotationRows']) ?? localMatchStats.rotationRows,
              rotationTeam,
              rotation: rotationFilter === '' ? null : rotationFilter,
              partial: matchReport.stats.partial,
              rubricVersion: matchReport.stats.rubricVersion ?? localMatchStats.rubricVersion,
            } as MatchStats)
          : null,
        reportScope === 'set' ? currentSet?.id : undefined,
        rotationTeam,
        rotationFilter,
      )
    : localMatchStats
  const conceded = currentSet ? teamPointsConceded(currentSet) : { home: 0, away: 0 }
  const matches = useMemo(
    () => (project && currentSet ? matchingRallies(project, { ...criteria, setId: currentSet.id }) : []),
    [project, currentSet, criteria],
  )
  const shownRallies = currentSet ? visibleRallies(currentSet, reviewFilter) : []

  useEffect(() => {
    setReelLinks(null)
  }, [project, currentSet?.id, criteria])

  useEffect(() => {
    if (view === 'backup') {
      void refreshHistory()
    }
  }, [view, source, project?.revision])

  useEffect(() => {
    void refreshClubLists()
  }, [session.mode, session.user?.id, project?.revision])

  useEffect(() => {
    if (!project || source !== 'api') {
      return
    }
    let cancelled = false
    ;(async () => {
      const nextTimes = { ...timesByVideo }
      let changed = false
      for (const set of project.sets) {
        if (!set.videoId) continue
        try {
          const timing = await getTiming(set.videoId)
          if (cancelled) return
          nextTimes[set.videoId] = timing.times
          changed = true
        } catch {
          // Timing is optional until the server exposes it. Frame step then uses fps.
        }
      }
      if (!cancelled && changed) {
        setTimesByVideo(nextTimes)
      }
    })()
    return () => {
      cancelled = true
    }
  }, [project, source])

  function applyVideoSeek() {
    const video = videoRef.current
    const time = pendingSeek.current
    if (!video || time === null) {
      return
    }
    const apply = () => {
      video.currentTime = time
      pendingSeek.current = null
    }
    if (video.readyState >= 1) {
      apply()
      return
    }
    video.addEventListener('loadedmetadata', apply, { once: true })
  }

  async function expireClubSession() {
    saveGeneration.current += 1
    setView('review')
    clearPrivateCache()
    setProject(null)
    setUndo([])
    setTimesByVideo({})
    setHistoryRows([])
    setPlaylists([])
    setCorrections([])
    setMembers([])
    setReelLinks(null)
    setConflict(null)
    setDirty(false)
    setRallyId(null)
    setContactId(null)
    try {
      const next = await getSession()
      if (needsClubLogin(next) || next.mode === 'club') {
        try {
          setClubs(await getClubs())
        } catch {
          setClubs([])
        }
      }
      setSession(next)
      sessionRef.current = next
    } catch {
      try {
        setClubs(await getClubs())
      } catch {
        setClubs([])
      }
      setSession({
        mode: 'club',
        user: null,
        club: null,
        owner: false,
        policy: { ballDetection: false, rallySuggestions: false, playerUpload: false, playerExport: false },
      })
    }
    setStatus('Sign in to open club film')
    setError('The club session ended. Private film was cleared from this browser.')
  }

  async function openClubProject(nextSession: Session) {
    saveGeneration.current += 1
    setView('review')
    setSession(nextSession)
    sessionRef.current = nextSession
    setLoginError(null)
    const remote = await getProject()
    setProject(remote)
    revisionRef.current = remote.revision
    setSource('api')
    setSetId(remote.sets[0]?.id ?? '')
    setRallyId(null)
    setUndo([])
    setStatus(`Loaded ${nextSession.club?.name ?? 'club'} film`)
  }

  async function persistLatest() {
    const next = projectRef.current
    if (!next) {
      return
    }
    const generation = saveGeneration.current
    const saveScope = `${sessionRef.current.mode}:${sessionRef.current.club?.id ?? 'local'}`
    if (sessionRef.current.mode === 'local') {
      saveLocalProject(next)
      saveLocalTimes(timesRef.current)
    }
    if (sourceRef.current !== 'api') {
      setDirty(false)
      setSaveNote('Saved in this browser')
      return
    }
    if (!canEditProject(sessionRef.current)) {
      setDirty(false)
      return
    }
    // Two saves at once would send the same revision, and the second would look like somebody else's edit.
    if (saving.current) {
      return
    }
    saving.current = true
    let again = true
    try {
      const saved = await putProject(stampRevision(next, revisionRef.current))
      if (saveScope !== `${sessionRef.current.mode}:${sessionRef.current.club?.id ?? 'local'}`) {
        return
      }
      revisionRef.current = saved.revision
      if (saveGeneration.current !== generation) {
        setProject((current) => (current ? stampRevision(current, saved.revision) : current))
        return
      }
      setProject(saved)
      setDirty(false)
      setSaveNote(`Saved revision ${saved.revision}`)
    } catch (caught) {
      again = !(caught instanceof ApiError && [401, 403, 409].includes(caught.status))
      if (caught instanceof ApiError && caught.status === 401) {
        if (sessionRef.current.mode === 'club') {
          void expireClubSession()
          return
        }
      }
      if (caught instanceof ApiError && caught.status === 403) {
        setError('This role cannot save the project.')
        setStatus('Save blocked')
        return
      }
      if (caught instanceof ApiError && caught.status === 409) {
        try {
          const latest = await getProject()
          revisionRef.current = latest.revision
          setConflict(latest)
        } catch {
          setConflict(next)
        }
        setError('Another save reached the server first. Reload their copy or keep yours.')
        return
      }
      setError('Could not save to the server. Edits stay in this browser until the next successful save.')
      setStatus('Save failed')
    } finally {
      saving.current = false
      // An edit made during this save still needs its own.
      if (again && saveGeneration.current !== generation) {
        setProject((current) => (current ? { ...current } : current))
      }
    }
  }

  function commit(next: Project) {
    if (!canEditProject(sessionRef.current)) {
      setError('This role can watch film and send suggestions. A coach saves the edit.')
      return
    }
    saveGeneration.current += 1
    if (project) {
      setUndo((stack) => [...stack.slice(-49), project])
    }
    setProject(next)
    setDirty(true)
    setSaveNote('')
    setError(null)
  }

  // The server already saved this revision, so local undo must not step back past it.
  function adoptServerProject(saved: Project) {
    setUndo([])
    // An edit made while the request was running is not saved yet. Let the coach choose.
    if (dirtyRef.current) {
      setConflict(saved)
      return
    }
    saveGeneration.current += 1
    revisionRef.current = saved.revision
    setProject(saved)
    setDirty(false)
    setSaveNote(`Saved revision ${saved.revision}`)
  }

  function mutateSet(next: MatchSet) {
    if (!project) return
    commit(replaceSet(project, next))
  }

  function undoLast() {
    if (!canEditProject(sessionRef.current)) return
    const previous = undo[undo.length - 1]
    if (!previous) return
    saveGeneration.current += 1
    setUndo((stack) => stack.slice(0, -1))
    setProject(stampRevision(previous, revisionRef.current))
    setDirty(true)
  }

  function seek(time: number, keepRallyId?: string | null) {
    if (!currentSet) return
    clip.cancel()
    const next = clampTime(time, currentSet.duration || time)
    setPlayhead(next)
    pendingSeek.current = next
    applyVideoSeek()
    if (keepRallyId) {
      setRallyId(keepRallyId)
      return
    }
    const hit = rallyAtTime(currentSet, next)
    if (hit) {
      setRallyId(hit.id)
    }
  }

  function step(delta: number) {
    if (!currentSet) return
    seek(stepTime(times, currentSet.fps, playhead, delta))
  }

  function togglePlay() {
    clip.cancel()
    setPlaying((value) => !value)
  }

  function selectRally(rally: Rally) {
    setRallyId(rally.id)
    setContactId(rally.contacts[0]?.id ?? null)
    seek(rally.start, rally.id)
    setPlaying(false)
  }

  function markWinner(winner: Rally['winner']) {
    if (!currentSet || !currentRally) return
    mutateSet(updateRally(currentSet, currentRally.id, { winner, confirmed: false }))
  }

  function confirmRally() {
    if (!currentSet || !currentRally || !currentRally.winner) return
    mutateSet(updateRally(currentSet, currentRally.id, { confirmed: true }))
  }

  function toggleRallySelected(rallyId: string, checked: boolean) {
    setSelectedRallyIds((current) => {
      if (checked) {
        return current.includes(rallyId) ? current : [...current, rallyId]
      }
      return current.filter((id) => id !== rallyId)
    })
  }

  function applyBatch(result: { set: MatchSet; changed: string[]; skipped: SkipReason[] }) {
    setBatchSkipped(result.skipped)
    if (result.changed.length === 0) {
      setStatus(result.skipped[0]?.reason ?? 'No rallies changed.')
      return
    }
    mutateSet(result.set)
    setStatus(
      result.skipped.length > 0
        ? `Updated ${result.changed.length} rallies. ${result.skipped.length} skipped.`
        : `Updated ${result.changed.length} rallies.`,
    )
  }

  async function attachFilm(file: File, mode: 'fresh' | 'relink') {
    if (!project || !currentSet) return
    if (!canUpload(sessionRef.current)) {
      setError('This role cannot upload film.')
      return
    }
    try {
      const imported = await postVideo(file)
      setTimesByVideo((current) => ({ ...current, [imported.videoId]: imported.times }))
      setSource('api')
      if (mode === 'relink') {
        if (currentSet.videoId) await carryRestriction(imported.videoId, currentSet.videoId)
        mutateSet(relinkVideo(currentSet, imported.videoId, imported.duration, imported.fps))
        setStatus('Film relinked. Existing cuts and tags were kept.')
        return
      }
      const near: Side = project.sets.at(-1)?.near === 'home' ? 'away' : 'home'
      const nextSet = {
        ...blankSet(project, `Set ${project.sets.length + 1}`, near),
        videoId: imported.videoId,
        duration: imported.duration,
        fps: imported.fps,
      }
      commit({ ...project, sets: [...project.sets, nextSet] })
      setSetId(nextSet.id)
      setRallyId(null)
      setStatus('Video imported into a fresh set. Add cuts by hand or load suggestions.')
    } catch {
      setError(mode === 'relink' ? 'Relink needs the local server and a readable video file.' : 'Video import needs the local server. Start it, then choose the file again.')
    }
  }

  async function importVideo(file: File) {
    await attachFilm(file, 'fresh')
  }

  async function loadSuggestions(file?: File) {
    if (!modelsOn) {
      setError('Detection is off. Insert, split and trim rallies by hand.')
      return
    }
    if (!suggestionsLocal || !sessionRef.current.policy.rallySuggestions || (!file && !sessionRef.current.policy.ballDetection)) {
      setError('Analysis is off. Insert, split and trim rallies by hand.')
      return
    }
    if (!canEditProject(sessionRef.current)) {
      setError('This role cannot change rally cuts.')
      return
    }
    if (!currentSet?.videoId) {
      setError('Import a video into this set before asking for rally suggestions.')
      return
    }
    const padding = Number(cutPadding)
    if (!(padding >= 0 && padding <= 60)) {
      setError('Cut padding must be between 0 and 60 seconds.')
      return
    }
    try {
      const result = await postSuggestions(currentSet.videoId, file, padding)
      mutateSet(applySuggestions(currentSet, result.intervals))
      setStatus(file ? 'Starter proposals added. Edited rallies were kept.' : 'Local detector proposals added. Edited rallies were kept.')
    } catch {
      setError('Suggestions need the local server. You can still cut rallies by hand.')
    }
  }

  async function renderReel() {
    if (!canExport(sessionRef.current)) {
      setError('This role cannot export film.')
      return
    }
    const intervals = uniqueRallyIntervals(matches).filter((item) => item.videoId === currentSet?.videoId)
    const videoId = currentSet?.videoId
    if (!videoId) {
      setError('This set has no video to export. Import or relink film first.')
      return
    }
    if (intervals.length === 0) {
      setError('No matching confirmed rallies on this set.')
      return
    }
    try {
      const reel = await postReel({
        videoId,
        intervals: intervals.map(({ id, start, end }) => ({ id, start, end })),
        before: 2,
        after: 1,
      })
      setReelLinks(reel)
      setStatus(`Reel ready with ${intervals.length} rallies`)
    } catch {
      setError('Reel export needs the local server.')
    }
  }

  function focusCourtRally(nextSetId: string, nextRallyId: string, time: number) {
    clip.cancel()
    setSetId(nextSetId)
    setRallyId(nextRallyId)
    setContactId(null)
    setPlayhead(time)
    setPlaying(false)
    pendingSeek.current = time
  }

  function openFromCourt(nextSetId: string, nextRallyId: string, nextContactId: string, target: OpenTarget) {
    const set = project?.sets.find((item) => item.id === nextSetId)
    const rally = set?.rallies.find((item) => item.id === nextRallyId)
    const contact = rally?.contacts.find((item) => item.id === nextContactId)
    if (!set || !rally || !contact) return
    const window = target === 'contact' ? contactClip(contact.time, set.duration) : rallyClip(rally)
    focusCourtRally(nextSetId, nextRallyId, window.start)
    setContactId(nextContactId)
    setView('review')
    showFilm.current = true
    if (set.videoId) {
      clip.start(window.end)
      setPlaying(true)
    }
  }

  function placeCourtPoint(point: { x: number; y: number }) {
    if (!project || !currentSet || !currentRally || !currentContact) return
    if (!canEditProject(sessionRef.current)) return
    const patch = courtClickPatch(currentContact, placeEnd ? 'end' : 'origin', point)
    mutateSet(updateContact(currentSet, currentRally.id, currentContact.id, patch))
  }

  async function restoreFile(file: File) {
    if (!canEditProject(sessionRef.current)) {
      setError('This role cannot restore a project.')
      return
    }
    try {
      const restored = restoreProjectJson(await file.text())
      if (sourceRef.current === 'api') {
        try {
          const latest = await getProject()
          revisionRef.current = latest.revision
        } catch {
          // Keep the last known revision if the refresh fails.
        }
      }
      commit(stampRevision(restored, revisionRef.current))
      setSetId(restored.sets[0]?.id ?? '')
      setRallyId(null)
      setStatus('Project restored from JSON. Relink film on each set if the video IDs are missing.')
    } catch {
      setError('That file is not a Behind 6 project.')
    }
  }

  async function refreshClubLists() {
    if (sessionRef.current.mode !== 'club' || !sessionRef.current.user) {
      setMembers([])
      setPlaylists([])
      setCorrections([])
      return
    }
    try {
      setPlaylists(await getPlaylists())
    } catch {
      setPlaylists([])
    }
    try {
      setCorrections(await getCorrections())
    } catch {
      setCorrections([])
    }
    if (canAdmin(sessionRef.current) || sessionRef.current.user) {
      try {
        setMembers(await getMembers())
      } catch {
        setMembers([])
      }
    }
  }

  if (needsClubLogin(session)) {
    return (
      <ClubLoginScreen
        clubs={clubs}
        error={loginError ?? error}
        onLogin={(input) => {
          void (async () => {
            try {
              const next = await loginClub(input)
              await openClubProject(next)
              await refreshClubLists()
            } catch {
              setLoginError('That club, name or password did not match.')
            }
          })()
        }}
      />
    )
  }

  if (!project || !currentSet || !scored) {
    return <p className="hint" style={{ padding: 24 }}>Opening Behind 6</p>
  }

  const reportSet = matchReport?.sets.find((item) => item.id === currentSet.id)
  const homeScore = reportSet?.homeScore ?? report?.homeScore ?? scored.homeScore
  const awayScore = reportSet?.awayScore ?? report?.awayScore ?? scored.awayScore
  const currentRow = scored.rows.find((row) => row.rallyId === currentRally?.id)
  const rallyNear = currentRow?.near ?? currentSet.near
  const serverId = currentRow?.serverPlayerId ?? null
  const onCourtIds = currentContact
    ? (currentContact.team === 'home' ? currentRow?.homeLineup : currentRow?.awayLineup) ?? (currentContact.team === 'home' ? currentSet.homeLineup : currentSet.awayLineup)
    : []

  function openRallyId(rallyId: string) {
    if (!project) return
    for (const set of project.sets) {
      const rally = set.rallies.find((item) => item.id === rallyId)
      if (rally) {
        setSetId(set.id)
        selectRally(rally)
        setView('review')
        return
      }
    }
  }

  async function refreshHistory() {
    if (sourceRef.current !== 'api') {
      setHistoryAvailable(false)
      setHistoryRows([])
      return
    }
    try {
      const history = await getHistory()
      setHistoryAvailable(true)
      setHistoryRows(history.revisions)
    } catch {
      setHistoryAvailable(false)
      setHistoryRows([])
    }
  }

  async function inspectRevision(revision: number) {
    try {
      const snapshot = await getHistoryRevision(revision)
      setInspecting(revision)
      setStatus(`Inspecting revision ${revision}: ${snapshot.name}`)
    } catch {
      setError('That revision is not on the server.')
    }
  }

  async function restoreRevision(revision: number) {
    if (!canEditProject(sessionRef.current)) {
      setError('This role cannot restore a revision.')
      return
    }
    try {
      const snapshot = await getHistoryRevision(revision)
      if (sourceRef.current === 'api') {
        const latest = await getProject()
        revisionRef.current = latest.revision
      }
      commit(stampRevision(snapshot, revisionRef.current))
      setSetId(snapshot.sets[0]?.id ?? '')
      setRallyId(null)
      setInspecting(null)
      setStatus(`Restored revision ${revision} as a new save. Earlier revisions stay in history.`)
      void refreshHistory()
    } catch {
      setError('Could not restore that revision.')
    }
  }

  const navViews: View[] = [
    'review', 'court', 'report', 'team', 'backup',
    ...(source === 'api' && canEdit ? ['tracking' as View] : []),
    ...(source === 'api' && session.mode === 'club' && canEdit ? ['providers' as View] : []),
    ...(source === 'api' ? ['season' as View] : []),
  ]

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <h1>Behind 6</h1>
          <small>
            {project.name} · {source === 'api' ? 'server project' : 'local sample'}
            {session.mode === 'club' && session.user ? ` · ${session.club?.name ?? 'Club'} · ${session.user.name} · ${session.user.role}` : ''}
          </small>
        </div>
        <nav className="nav" aria-label="Main views">
          {navViews.map((item) => (
            <button key={item} aria-pressed={view === item} onClick={() => setView(item)}>
              {VIEW_LABELS[item]}
            </button>
          ))}
        </nav>
        {session.mode === 'club' ? (
          <button
            onClick={() => {
              void (async () => {
                try {
                  await logoutClub()
                } catch {
                  // Clear local copies even if the logout call fails.
                }
                await expireClubSession()
              })()
            }}
          >
            Sign out
          </button>
        ) : null}
      </header>

      {error ? <p className="banner error" role="alert">{error}</p> : null}
      {conflict ? (
        <p className="banner conflict" role="alert">
          A newer project is on the server.
          <button onClick={() => { revisionRef.current = conflict.revision; setProject(conflict); setConflict(null); setDirty(false); setError(null) }}>Load server copy</button>
          <button onClick={() => {
            revisionRef.current = conflict.revision
            setProject((current) => (current ? stampRevision(current, conflict.revision) : current))
            setConflict(null)
            setDirty(true)
          }}>Keep my edits</button>
        </p>
      ) : null}

      {view === 'review' || view === 'team' ? <div className="toolbar">
        <div className="row">
          <label className="field">
            Import video into a fresh set
            <input type="file" accept="video/*" disabled={!uploadAllowed} onChange={(event) => { const file = event.target.files?.[0]; if (file) void importVideo(file) }} />
          </label>
          <label className="field">
            Relink film on this set
            <input type="file" accept="video/*" disabled={!uploadAllowed} onChange={(event) => { const file = event.target.files?.[0]; if (file) void attachFilm(file, 'relink') }} />
          </label>
          <button aria-pressed={detectionEnabled} onClick={() => setModelsOn((value) => !value)} disabled={!session.policy.ballDetection}>
            {detectionEnabled ? 'Detection on' : 'Detection off'}
          </button>
          <button onClick={() => setSuggestionsLocal((value) => !value)} aria-pressed={suggestionsEnabled} disabled={!session.policy.rallySuggestions}>
            {suggestionsEnabled ? 'Suggestions on' : 'Suggestions off'}
          </button>
          <button onClick={() => void loadSuggestions()} disabled={!currentSet.videoId || !detectionEnabled || !suggestionsEnabled || !canEdit}>Run local detector</button>
          <label className="field">
            Cut padding (seconds)
            <input type="number" min="0" max="60" step="0.1" value={cutPadding} disabled={!canEdit} onChange={(event) => setCutPadding(event.target.value)} />
          </label>
          <label className="field">
            Import starter proposals
            <input type="file" accept=".json,.csv,application/json,text/csv" disabled={!canEdit} onChange={(event) => { const file = event.target.files?.[0]; if (file) void loadSuggestions(file) }} />
          </label>
        </div>
        <p className="hint">
          {detectionEnabled || suggestionsEnabled
            ? 'Manual cuts stay available with detection off. Relink keeps the restored cuts. Space plays, arrows step frames, 1 or 2 marks the winner, Z undoes.'
            : 'Manual review is on. Insert, split and trim rallies by hand. Scoring, reports and export still work with every model off.'}
        </p>
      </div> : null}

      {view === 'review' ? (
        <div className="workspace">
          <aside className="panel sidebar">
            <strong>Sets</strong>
            <div className="set-list">
              {project.sets.map((set) => (
                <button key={set.id} aria-current={set.id === currentSet.id} onClick={() => { clip.cancel(); setSetId(set.id); setRallyId(null); setPlayhead(0); setSelectedRallyIds([]); setBatchSkipped([]) }}>
                  {set.name} · {set.near === 'home' ? project.home.name : project.away.name} near
                </button>
              ))}
            </div>
            <div className="scoreboard" aria-live="polite">
              <div><small>{project.home.name}</small><strong>{homeScore}</strong></div>
              <span>to</span>
              <div><small>{project.away.name}</small><strong>{awayScore}</strong></div>
            </div>
            <p className="hint">
              Serving {sideName(project, currentRow?.server ?? currentSet.firstServer)}
              {serverId ? ` · ${playerLabel(project, currentRow?.server ?? currentSet.firstServer, serverId)}` : ''}
              {` · ${project.home.name} rotation ${currentRow?.homeRotation ?? currentSet.homeRotation} · ${project.away.name} rotation ${currentRow?.awayRotation ?? currentSet.awayRotation}`}
              {` · ${rallyNear === 'home' ? project.home.name : project.away.name} near`}
            </p>
            <div className="lineup-strip">
              <small>{project.home.name} on court</small>
              <div>{(currentRow?.homeLineup ?? currentSet.homeLineup).map((playerId, index) => (
                <span key={`home-${index}`}>{index + 1}. {playerLabel(project, 'home', playerId)}</span>
              ))}</div>
              <small>{project.away.name} on court</small>
              <div>{(currentRow?.awayLineup ?? currentSet.awayLineup).map((playerId, index) => (
                <span key={`away-${index}`}>{index + 1}. {playerLabel(project, 'away', playerId)}</span>
              ))}</div>
            </div>
            {scored.conflicts.length > 0 ? (
              <div className="banner error" role="status">
                {scored.conflicts.map((item) => <p key={item}>{item}</p>)}
              </div>
            ) : null}
            <BulkReviewPanel
              filter={reviewFilter}
              selectedCount={selectedRallyIds.length}
              visibleCount={shownRallies.length}
              skipped={batchSkipped}
              canEdit={canEdit}
              homeName={project.home.name}
              awayName={project.away.name}
              onFilter={(next) => {
                setReviewFilter(next)
                setBatchSkipped([])
              }}
              onSelectVisible={() => setSelectedRallyIds(shownRallies.map((rally) => rally.id))}
              onClear={() => setSelectedRallyIds([])}
              onConfirm={() => applyBatch(confirmSelected(currentSet, selectedRallyIds))}
              onUnconfirm={() => applyBatch(unconfirmSelected(currentSet, selectedRallyIds))}
              onCorrect={(winner) => applyBatch(correctSelected(currentSet, selectedRallyIds, winner))}
            />
            <div className="rally-list">
              {shownRallies.map((rally) => {
                const index = currentSet.rallies.findIndex((item) => item.id === rally.id)
                return (
                  <div className="rally-row" key={rally.id}>
                    <input
                      type="checkbox"
                      aria-label={`Select rally ${index + 1}`}
                      checked={selectedRallyIds.includes(rally.id)}
                      onChange={(event) => toggleRallySelected(rally.id, event.target.checked)}
                    />
                    <button aria-current={rally.id === currentRally?.id} onClick={() => selectRally(rally)}>
                      Rally {index + 1} · {rally.start.toFixed(1)}s · {rally.winner === 'replay' ? 'let' : (rally.winner ?? 'open')}{rally.confirmed ? ' · confirmed' : ''}
                    </button>
                  </div>
                )
              })}
            </div>
          </aside>

          <section className="stage">
            <div className="video-wrap" ref={filmRef} tabIndex={-1} role="group" aria-label="Match film" onClick={calibration.onVideoClick}>
              {source === 'api' && currentSet.videoId ? (
                <FilmNotice videoId={currentSet.videoId} player={session.user?.role === 'player'} canRelink={uploadAllowed && canEdit} onRelink={(file) => void attachFilm(file, 'relink')} />
              ) : null}
              {currentSet.videoId ? (
                <video
                  ref={videoRef}
                  src={videoUrl(currentSet.videoId)}
                  onLoadedMetadata={() => applyVideoSeek()}
                  onTimeUpdate={(event) => { setPlayhead(event.currentTarget.currentTime); clip.check() }}
                  onEnded={() => { clip.cancel(); setPlaying(false) }}
                />
              ) : (
                <div className="video-fallback">
                  <div>
                    <strong>No film on this set yet</strong>
                    <p>The sample still lets you review tags, scores and the court. Import a recording to play the source.</p>
                  </div>
                </div>
              )}
              {calibrating || calibration.lines ? <div className="corners" aria-hidden="true" /> : null}
              {currentSet.videoId ? <CalibrationOverlay key={currentSet.videoId} control={calibration} videoRef={videoRef} /> : null}
            </div>
            <div className="transport">
              <button onClick={togglePlay}>{playing ? 'Pause' : 'Play'}</button>
              <button onClick={() => step(-1)}>Previous frame</button>
              <button onClick={() => step(1)}>Next frame</button>
              <span className="hint">{playhead.toFixed(2)}s / {(currentSet.duration || 0).toFixed(2)}s</span>
              <button onClick={() => mutateSet(insertRally(currentSet, playhead))} disabled={!canEdit}>Insert rally</button>
              <button onClick={() => currentRally && mutateSet(splitRally(currentSet, currentRally.id, playhead))} disabled={!currentRally || !canEdit}>Split</button>
              <button onClick={() => currentRally && mutateSet(mergeWithNext(currentSet, currentRally.id))} disabled={!currentRally || !canEdit}>Merge next</button>
              <button onClick={() => currentRally && mutateSet(trimRally(currentSet, currentRally.id, playhead, currentRally.end))} disabled={!currentRally || !canEdit}>Trim start</button>
              <button onClick={() => currentRally && mutateSet(trimRally(currentSet, currentRally.id, currentRally.start, playhead))} disabled={!currentRally || !canEdit}>Trim end</button>
            </div>
            <div
              className="timeline"
              onClick={(event) => {
                const rect = event.currentTarget.getBoundingClientRect()
                const ratio = (event.clientX - rect.left) / rect.width
                seek(ratio * (currentSet.duration || 1))
              }}
            >
              {currentSet.rallies.map((rally) => {
                const duration = currentSet.duration || 1
                return (
                  <button
                    key={rally.id}
                    className={`rally${rally.confirmed ? ' confirmed' : ''}${rally.id === currentRally?.id ? ' selected' : ''}`}
                    style={{ left: `${(rally.start / duration) * 100}%`, width: `${Math.max(1.5, ((rally.end - rally.start) / duration) * 100)}%` }}
                    onClick={() => selectRally(rally)}
                  >
                    {rally.winner === 'replay' ? 'let' : (rally.winner ?? '·')}
                  </button>
                )
              })}
              <div className="playhead" style={{ left: `${((playhead / (currentSet.duration || 1)) * 100)}%` }} />
            </div>
          </section>

          <aside className="panel inspector">
            <strong>Selected rally</strong>
            {currentRally ? (
              <div className="stack">
                <p className="hint">{currentRally.start.toFixed(2)}s to {currentRally.end.toFixed(2)}s</p>
                <div className="row">
                  <button onClick={() => markWinner('home')} disabled={!canEdit}>{project.home.name} won</button>
                  <button onClick={() => markWinner('away')} disabled={!canEdit}>{project.away.name} won</button>
                  <button onClick={() => markWinner('replay')} disabled={!canEdit}>Replay</button>
                </div>
                <button className="primary" onClick={confirmRally} disabled={!currentRally.winner || !canEdit}>Confirm point</button>
                <button onClick={() => applyBatch(unconfirmSelected(currentSet, [currentRally.id]))} disabled={!currentRally.confirmed || !canEdit}>Unconfirm point</button>
                <label className="field">Point cause
                  <select
                    aria-label="Point cause"
                    value={currentRally.cause ?? ''}
                    disabled={!canEdit}
                    onChange={(event) => mutateSet(updateRally(currentSet, currentRally.id, { cause: event.target.value || null }))}
                  >
                    <option value="">Unset</option>
                    {['kill', 'ace', 'block', 'attackError', 'serveError', 'receptionError', 'blockError', 'otherError', 'unknown'].map((cause) => (
                      <option key={cause} value={cause}>{cause}</option>
                    ))}
                  </select>
                </label>
                <div className="stack">
                  <strong>Before this rally</strong>
                  <div className="stack" aria-label="Lineup changes before this rally">
                    <strong>Lineup change</strong>
                    <div className="grid-2">
                      <label className="field">Lineup team
                        <select aria-label="Lineup team" value={lineupTeam} onChange={(event) => { setLineupTeam(event.target.value as Side); setLineupPlayer('') }}>
                          <option value="home">{project.home.name}</option><option value="away">{project.away.name}</option>
                        </select>
                      </label>
                      <label className="field">Change
                        <select aria-label="Lineup change type" value={lineupKind} onChange={(event) => { setLineupKind(event.target.value as typeof lineupKind); setLineupPlayer('') }}>
                          <option value="substitution">Substitute</option><option value="libero">Libero replace</option><option value="return">Return</option>
                        </select>
                      </label>
                      <label className="field">Serving slot
                        <select aria-label="Lineup slot" value={lineupSlot} onChange={(event) => { setLineupSlot(Number(event.target.value)); setLineupPlayer('') }}>
                          {Array.from({ length: 6 }, (_, index) => <option key={index + 1} value={index + 1}>Slot {index + 1}</option>)}
                        </select>
                      </label>
                      <label className="field">Lineup player
                        <select aria-label="Lineup player" value={lineupPlayer} onChange={(event) => setLineupPlayer(event.target.value)}>
                          <option value="">Choose player</option>
                          {teamOf(project, lineupTeam).players.map((player) => {
                            const active = (lineupTeam === 'home' ? currentRow?.homeLineup : currentRow?.awayLineup) ?? (lineupTeam === 'home' ? currentSet.homeLineup : currentSet.awayLineup)
                            const occupiedElsewhere = active.includes(player.id) && active[lineupSlot - 1] !== player.id
                            const noOp = active[lineupSlot - 1] === player.id && lineupKind !== 'return'
                            const invalidReturn = lineupKind === 'return' && active[lineupSlot - 1] !== player.id
                            return <option key={player.id} value={player.id} disabled={occupiedElsewhere || noOp || invalidReturn}>{formatPlayer(player)}</option>
                          })}
                        </select>
                      </label>
                    </div>
                    <button disabled={!canEdit || !lineupPlayer || !currentRally} onClick={() => {
                      if (!currentRally || !lineupPlayer) return
                      mutateSet(addSetChange(currentSet, { id: newId(), rallyId: currentRally.id, kind: lineupKind, team: lineupTeam, slot: lineupSlot, playerId: lineupPlayer, lineupVersion: 1, reason: lineupKind }))
                    }}>Add lineup change</button>
                    {(currentSet.changes ?? []).filter((change) => change.rallyId === currentRally.id && ['substitution', 'libero', 'return'].includes(change.kind)).map((change) => (
                      <div className="row" key={change.id}>
                        <span>{change.kind === 'substitution' ? 'Substitute' : change.kind === 'libero' ? 'Libero replace' : 'Return'} · {change.team ?? 'unknown'} slot {change.slot ?? '?'} · {playerLabel(project, change.team ?? 'home', change.playerId ?? null)}{change.lineupVersion !== 1 ? ' · legacy, inactive' : ''}</span>
                        {change.lineupVersion === 1 ? <button aria-label={`Remove lineup change ${change.id}`} disabled={!canEdit} onClick={() => mutateSet({ ...currentSet, complete: false, changes: (currentSet.changes ?? []).filter((item) => item.id !== change.id) })}>Remove</button> : null}
                      </div>
                    ))}
                  </div>
                  <div className="row">
                    <button onClick={() => mutateSet(addSetChange(currentSet, { id: newId(), rallyId: currentRally.id, kind: 'switch', reason: 'side change' }))} disabled={!canEdit}>Switch sides</button>
                    <button onClick={() => mutateSet(addSetChange(currentSet, { id: newId(), rallyId: currentRally.id, kind: 'checkpoint', homeScore: currentRow?.homeScore ?? 0, awayScore: currentRow?.awayScore ?? 0, reason: 'scorebook' }))} disabled={!canEdit}>Add checkpoint</button>
                  </div>
                  <div className="grid-2">
                    <button onClick={() => mutateSet(addSetChange(currentSet, { id: newId(), rallyId: currentRally.id, kind: 'adjustment', team: 'home', delta: 1, reason: 'score adjustment' }))} disabled={!canEdit}>{project.home.name} +1</button>
                    <button onClick={() => mutateSet(addSetChange(currentSet, { id: newId(), rallyId: currentRally.id, kind: 'adjustment', team: 'away', delta: 1, reason: 'score adjustment' }))} disabled={!canEdit}>{project.away.name} +1</button>
                    <button onClick={() => mutateSet(addSetChange(currentSet, { id: newId(), rallyId: currentRally.id, kind: 'sanction', team: 'home', reason: 'sanction' }))} disabled={!canEdit}>Sanction {project.home.name}</button>
                    <button onClick={() => mutateSet(addSetChange(currentSet, { id: newId(), rallyId: currentRally.id, kind: 'sanction', team: 'away', reason: 'sanction' }))} disabled={!canEdit}>Sanction {project.away.name}</button>
                  </div>
                  {(currentSet.changes ?? []).filter((change) => change.rallyId === currentRally.id && change.kind !== 'substitution' && change.kind !== 'libero' && change.kind !== 'return').map((change) => (
                    <p className="hint" key={change.id}>{change.kind}{change.reason ? ` · ${change.reason}` : ''}</p>
                  ))}
                </div>
                <label className="field">
                  Add contact
                  <select
                    defaultValue=""
                    disabled={!canEdit}
                    onChange={(event) => {
                      const skill = event.target.value as Skill
                      if (!skill) return
                      const team: Side = currentRow?.server ?? 'home'
                      const added = addContact(currentSet, currentRally.id, { time: playhead, team, skill, playerId: null })
                      mutateSet(added.set)
                      setContactId(added.contactId)
                      event.target.value = ''
                    }}
                  >
                    <option value="">Choose a skill</option>
                    {SKILLS.map((skill) => <option key={skill} value={skill}>{skill}</option>)}
                  </select>
                </label>
                <div className="event-list">
                  {currentRally.contacts.map((contact) => (
                    <button key={contact.id} aria-current={contact.id === contactId} onClick={() => { setContactId(contact.id); seek(contact.time) }}>
                      {contact.time.toFixed(2)}s · {contact.skill} · {playerLabel(project, contact.team, contact.playerId)} · {contact.outcome}
                    </button>
                  ))}
                </div>
                {currentContact ? (
                  <div className="stack">
                    <SkillEditor
                      project={project}
                      set={currentSet}
                      rally={currentRally}
                      contact={currentContact}
                      onCourtIds={onCourtIds}
                      onChange={mutateSet}
                      disabled={!canEdit}
                    />
                    <p className="hint">
                      Origin {currentContact.origin ? `${currentContact.origin.x.toFixed(1)}, ${currentContact.origin.y.toFixed(1)}` : 'unknown'}
                      {' · '}
                      End {resolvedEnd(currentContact, currentRally.contacts) ? 'linked or placed' : 'unknown'}
                    </p>
                    <div className="row">
                      <button onClick={() => { setEditCourt(true); setPlaceEnd(false); setView('court') }} disabled={!canEdit}>Place origin</button>
                      <button onClick={() => { setEditCourt(true); setPlaceEnd(true); setView('court') }} disabled={!canEdit}>Place end</button>
                    </div>
                  </div>
                ) : <p className="hint">Add a contact, then place it on the court.</p>}
              </div>
              ) : <p className="hint">Select a rally on the timeline or insert one at the playhead.</p>}
            {currentRally && canSuggestCorrection(session) ? (
              <div className="stack">
                <strong>Suggest a correction</strong>
                <label className="field">Note
                  <input aria-label="Correction note" value={correctionNote} onChange={(event) => setCorrectionNote(event.target.value)} />
                </label>
                <button
                  disabled={!correctionNote.trim()}
                  onClick={() => {
                    void (async () => {
                      try {
                        await postCorrection({ rallyId: currentRally.id, note: correctionNote.trim() })
                        setCorrectionNote('')
                        await refreshClubLists()
                        setStatus('Correction sent for review. The saved project is unchanged.')
                      } catch {
                        setError('Could not send that correction.')
                      }
                    })()
                  }}
                >
                  Send correction
                </button>
              </div>
            ) : null}
            {corrections.length > 0 ? (
              <div className="stack">
                <strong>Correction suggestions</strong>
                {corrections.map((item) => (
                  <div key={item.id} className="stack">
                    <p className="hint">{item.authorName ?? 'Member'} · {item.status} · {item.note}</p>
                    {canReviewCorrections(session) && item.status === 'open' ? (
                      <div className="row">
                        <button onClick={() => void patchCorrection(item.id, 'accepted').then(() => refreshClubLists())}>Accept note</button>
                        <button onClick={() => void patchCorrection(item.id, 'rejected').then(() => refreshClubLists())}>Reject note</button>
                      </div>
                    ) : null}
                  </div>
                ))}
                <p className="hint">Accepting a note does not rewrite the project. Save the actual edit after you review the film.</p>
              </div>
            ) : null}
            <CalibrationPanel
              control={calibration}
              onChange={mutateSet}
              onOpen={(nextRallyId, nextContactId, time) => {
                setContactId(nextContactId)
                setPlaying(false)
                seek(time, nextRallyId)
              }}
            />
          </aside>
        </div>
      ) : null}

      {view === 'court' ? (
        <section className="court-panel">
          <p className="hint">
            {rallyNear === 'home' ? project.home.name : project.away.name} is on the near side for this rally.
            {currentRow ? ` ${project.home.name} rotation ${currentRow.homeRotation}, ${project.away.name} rotation ${currentRow.awayRotation}.` : ''}
          </p>
          <CourtReport
            project={project}
            set={currentSet}
            selection={court}
            view={courtView}
            edit={editCourt}
            canEdit={canEdit}
            near={rallyNear}
            rallyId={rallyId}
            contactId={contactId}
            playhead={playhead}
            onSelection={setCourt}
            onView={setCourtView}
            onEdit={setEditCourt}
            onOpen={openFromCourt}
            onFocusRally={focusCourtRally}
            onSaveFilter={(name, next) => commit(saveFilter(project, name, next))}
            placing={currentContact ? `${placeEnd ? 'end' : 'origin'} of the ${currentContact.skill} at ${currentContact.time.toFixed(2)}s` : null}
            onSet={(next) => { setSetId(next); setRallyId(null); setContactId(null) }}
            onPlace={placeCourtPoint}
          />
          <div className="row">
            <button onClick={() => { setCalibrating(true); setCorners([]); setView('review') }} disabled={!canEdit}>Mark four floor corners on the video</button>
            <span className="hint">{calibrating ? `${corners.length} of 4 corners marked` : 'Calibration is optional.'}</span>
          </div>
        </section>
      ) : null}

      {view === 'report' ? (
        <section className="report-panel">
          <div className="scoreboard">
            <div><small>{project.home.name}</small><strong>{homeScore}</strong></div>
            <span>set score</span>
            <div><small>{project.away.name}</small><strong>{awayScore}</strong></div>
          </div>
          <div className="table-wrap"><table>
            <thead>
              <tr><th>Rally</th><th>Before</th><th>Server</th><th>Home rot</th><th>Away rot</th><th>Winner</th></tr>
            </thead>
            <tbody>
              {(report?.rows ?? scored.rows).map((row, index) => {
                const rally = currentSet.rallies.find((item) => item.id === row.rallyId)
                return (
                  <tr key={row.rallyId}>
                    <td><button onClick={() => rally && selectRally(rally)}>{index + 1}</button></td>
                    <td>{row.homeScore} to {row.awayScore}</td>
                    <td>{sideName(project, row.server)}</td>
                    <td>{row.homeRotation}</td>
                    <td>{row.awayRotation}</td>
                    <td>{rally?.winner ? sideName(project, rally.winner) : ''}</td>
                  </tr>
                )
              })}
            </tbody>
          </table></div>
          <div className="row">
            <button aria-pressed={reportScope === 'set'} onClick={() => setReportScope('set')}>This set</button>
            <button aria-pressed={reportScope === 'match'} onClick={() => setReportScope('match')}>Whole match</button>
          </div>
          {reportStats ? (
            <MatchStatsPanel
              project={project}
              setId={reportScope === 'set' ? currentSet.id : undefined}
              stats={reportStats}
              rotationTeam={rotationTeam}
              rotation={rotationFilter}
              onRotationTeam={setRotationTeam}
              onRotation={setRotationFilter}
              onOpenRally={openRallyId}
            />
          ) : null}
          {reportSet?.conflicts.length ? (
            <div className="banner error">{reportSet.conflicts.map((item) => <p key={item}>{item}</p>)}</div>
          ) : null}
          <h2>Verified totals</h2>
          <p className="hint">
            Only confirmed contacts count. A lone serve tag does not become an ace.
            {` ${project.home.name} conceded ${conceded.home}. ${project.away.name} conceded ${conceded.away}.`}
          </p>
          <div className="table-wrap"><table>
            <thead>
              <tr><th>Player</th><th>Attacks</th><th>Kills</th><th>Errors</th><th>Hit %</th><th>Digs</th><th>Aces</th><th>Conceded</th></tr>
            </thead>
            <tbody>
              {stats.map((row) => (
                <tr key={`${row.team}-${row.playerId ?? 'unknown'}`}>
                  <td>{playerLabel(project, row.team, row.playerId)}</td>
                  <td>{row.attacks}</td>
                  <td>{row.kills}</td>
                  <td>{row.errors}</td>
                  <td>{formatHitting(hittingPercentage(row.kills, row.errors, row.attacks))}</td>
                  <td>{row.digs}</td>
                  <td>{row.aces}</td>
                  <td>{row.pointsConceded}</td>
                </tr>
              ))}
            </tbody>
          </table></div>
          <h2>Named filter</h2>
          <div className="grid-2">
            <label className="field">Name<input aria-label="Name" value={filterName} onChange={(event) => setFilterName(event.target.value)} /></label>
            <label className="field">Team
              <select aria-label="Team" value={criteria.team ?? ''} onChange={(event) => setCriteria({ ...criteria, team: event.target.value === 'home' || event.target.value === 'away' ? event.target.value : undefined })}>
                <option value="">Both</option>
                <option value="home">{project.home.name}</option>
                <option value="away">{project.away.name}</option>
              </select>
            </label>
            <label className="field">Skill
              <select aria-label="Skill" value={criteria.skill ?? ''} onChange={(event) => setCriteria({ ...criteria, skill: SKILLS.includes(event.target.value as Skill) ? event.target.value as Skill : undefined })}>
                <option value="">Any</option>
                {SKILLS.map((skill) => <option key={skill} value={skill}>{skill}</option>)}
              </select>
            </label>
            <label className="field">Outcome
              <select aria-label="Outcome" value={criteria.outcome ?? ''} onChange={(event) => setCriteria({ ...criteria, outcome: event.target.value || undefined })}>
                <option value="">Any</option>
                {OUTCOMES.map((outcome) => <option key={outcome} value={outcome}>{outcome}</option>)}
              </select>
            </label>
            <label className="field">Player
              <select value={criteria.playerId ?? ''} onChange={(event) => setCriteria({ ...criteria, playerId: event.target.value || undefined })}>
                <option value="">Any</option>
                <option value="unknown">Unknown</option>
                {[...project.home.players, ...project.away.players].map((player) => (
                  <option key={player.id} value={player.id}>{formatPlayer(player)}</option>
                ))}
              </select>
            </label>
            <label className="field">Rotation
              <input type="number" min={1} max={6} value={criteria.rotation ?? ''} onChange={(event) => setCriteria({ ...criteria, rotation: event.target.value ? Number(event.target.value) : undefined })} />
            </label>
            <label className="field">Rotation belongs to
              <select value={criteria.rotationSide ?? ''} onChange={(event) => setCriteria({ ...criteria, rotationSide: event.target.value === 'home' || event.target.value === 'away' ? event.target.value : undefined })}>
                <option value="">Side of the contact</option>
                <option value="home">{project.home.name}</option>
                <option value="away">{project.away.name}</option>
              </select>
            </label>
            <label className="field">Result
              <select value={criteria.result ?? ''} onChange={(event) => setCriteria({ ...criteria, result: event.target.value === 'scored' || event.target.value === 'conceded' ? event.target.value : undefined, side: criteria.side ?? 'home' })}>
                <option value="">Any result</option>
                <option value="scored">Points scored</option>
                <option value="conceded">Points conceded</option>
              </select>
            </label>
            <label className="field">Result for
              <select value={criteria.side ?? 'home'} onChange={(event) => setCriteria({ ...criteria, side: event.target.value === 'away' ? 'away' : 'home' })}>
                <option value="home">{project.home.name}</option>
                <option value="away">{project.away.name}</option>
              </select>
            </label>
          </div>
          <CourtCriteriaNote project={project} criteria={criteria} onClear={setCriteria} />
          <div className="row">
            <button onClick={() => commit(saveFilter(project, filterName.trim() || 'Untitled filter', { ...criteria, setId: currentSet.id }))} disabled={!canEdit}>Save filter</button>
            <button className="primary" onClick={() => void renderReel()} disabled={!exportAllowed}>Download player reel</button>
            <button
              disabled={!exportAllowed}
              onClick={() => {
                void downloadApiFile(
                  exportCsvUrl({
                    setId: reportScope === 'set' ? currentSet.id : undefined,
                    rotationTeam,
                    rotation: rotationFilter === '' ? undefined : rotationFilter,
                  }),
                  'export.csv',
                ).catch(() => setError('CSV export needs the local server and export rights.'))
              }}
            >
              Download CSV report
            </button>
            <button
              disabled={!canSavePlaylist(session) || !currentSet.videoId}
              onClick={() => {
                void (async () => {
                  const intervals = uniqueRallyIntervals(matches)
                  if (!currentSet.videoId || intervals.length === 0) {
                    setError('No matching confirmed rallies on this set.')
                    return
                  }
                  try {
                    await postPlaylist({
                      name: filterName.trim() || 'Playlist',
                      videoId: currentSet.videoId,
                      intervals: intervals.map(({ id, start, end }) => ({ id, start, end })),
                      before: 2,
                      after: 1,
                    })
                    await refreshClubLists()
                    setStatus('Private playlist saved.')
                  } catch {
                    setError('Playlists need a signed in club session.')
                  }
                })()
              }}
            >
              Save private playlist
            </button>
          </div>
          {playlists.length > 0 ? (
            <div className="event-list">
              {playlists.map((playlist) => (
                <div key={playlist.id} className="row">
                  <span>{playlist.name} · {playlist.intervals.length} rallies</span>
                  <button onClick={() => void deletePlaylist(playlist.id).then(() => refreshClubLists())}>Delete playlist</button>
                </div>
              ))}
            </div>
          ) : null}
          <p className="hint">{uniqueRallyIntervals(matches).length} confirmed rallies match. Two contacts in one rally still make one clip.</p>
          <div className="event-list">
            {project.filters.map((filter) => (
              <button key={filter.name} onClick={() => { setFilterName(filter.name); setCriteria(filter.criteria as FilterCriteria) }}>{filter.name}</button>
            ))}
            {uniqueRallyIntervals(matches).map((interval) => (
              <button key={interval.id} onClick={() => {
                const rally = currentSet.rallies.find((item) => item.id === interval.id)
                if (rally) {
                  selectRally(rally)
                  setView('review')
                }
              }}>
                Watch rally {interval.start.toFixed(1)}s to {interval.end.toFixed(1)}s
              </button>
            ))}
          </div>
          {reelLinks ? (
            <p>
              <a href={reelLinks.url}>Download reel</a>
              {' · '}
              <a href={reelLinks.manifestUrl}>Download manifest</a>
            </p>
          ) : null}
          {source === 'api' && exportAllowed ? (
            <ExportsPanel setId={currentSet.id} matches={matches} reelName={filterName.trim() || 'Reel'} revision={project.revision} dirty={dirty} />
          ) : null}
          <h2>Complete set</h2>
          <div className="grid-2">
            <label className="field">Scorebook {project.home.name}<input value={expectedHome} onChange={(event) => setExpectedHome(event.target.value)} /></label>
            <label className="field">Scorebook {project.away.name}<input value={expectedAway} onChange={(event) => setExpectedAway(event.target.value)} /></label>
          </div>
          <button
            className="primary"
            disabled={!canEdit}
            onClick={() => {
              const check = scoreCheck(currentSet, Number(expectedHome), Number(expectedAway))
              if (!canComplete(currentSet)) {
                setError('Confirm every rally and mark a winner before completing the set.')
                return
              }
              if (!check.ok) {
                setError(`Score check failed. The film shows ${check.homeScore} to ${check.awayScore}.`)
                return
              }
              if (scored.conflicts.length > 0) {
                setError('Resolve score conflicts before completing the set.')
                return
              }
              mutateSet({ ...currentSet, complete: true })
              setStatus('Set complete. Scores match the scorebook.')
            }}
          >
            Complete set after score check
          </button>
          {currentSet.complete ? <p className="hint">This set is marked complete.</p> : null}
          <RuleWarnings warnings={ruleWarnings(project, currentSet.id)} />
        </section>
      ) : null}

      {view === 'team' ? (
        <section className="team-panel">
          {session.mode === 'local' && source === 'api' ? (
            <ClubSetupPanel
              onSetup={(input) => {
                void (async () => {
                  try {
                    const next = await setupClub(input)
                    await openClubProject(next)
                    await refreshClubLists()
                  } catch {
                    setError('Club setup needs the local server and a password of at least 8 characters.')
                  }
                })()
              }}
            />
          ) : null}
          {session.mode === 'club' && adminAllowed ? (
            <ClubAdminPanel
              session={session}
              members={members}
              onAddMember={(input) => {
                void createMember(input).then(() => refreshClubLists()).catch(() => setError('Could not add that member.'))
              }}
              onPatchMember={(id, patch) => {
                void patchMember(id, patch).then(() => refreshClubLists()).catch(() => setError('Could not update that member.'))
              }}
              onTransfer={(memberId) => {
                void transferClub(memberId)
                  .then(() => getSession())
                  .then((next) => {
                    setSession(next)
                    return refreshClubLists()
                  })
                  .catch(() => setError('Could not transfer ownership.'))
              }}
              onCreateClub={(input) => {
                void createClub(input)
                  .then((club) => setStatus(`Created isolated club ${club.name}. This session stayed on ${session.club?.name ?? 'the current club'}.`))
                  .catch(() => setError('Could not create that club.'))
              }}
              onPolicy={(patch: Partial<Policy>) => {
                const previous = session.policy
                setSession((current) => ({ ...current, policy: { ...current.policy, ...patch } }))
                void patchPolicy(patch)
                  .then((policy) => {
                    setSession((current) => ({ ...current, policy }))
                    setStatus('Analysis settings saved.')
                  })
                  .catch(() => {
                    setSession((current) => ({ ...current, policy: previous }))
                    setError('Could not save analysis settings.')
                  })
              }}
            />
          ) : null}
          <fieldset disabled={!canEdit} style={{ border: 0, margin: 0, padding: 0 }}>
          <label className="field">Match name
            <input value={project.name} onChange={(event) => commit({ ...project, name: event.target.value })} />
          </label>
          <div className="grid-2">
            {(['home', 'away'] as Side[]).map((side) => {
              const team = teamOf(project, side)
              return (
                <div key={side} className="stack">
                  <label className="field">{side === 'home' ? 'Home team' : 'Away team'}
                    <input value={team.name} onChange={(event) => commit({ ...project, [side]: { ...team, name: event.target.value } })} />
                  </label>
                  {team.players.map((player, index) => (
                    <div className="grid-2" key={player.id}>
                      <input aria-label={`${team.name} player ${index + 1} name`} value={player.name} onChange={(event) => {
                        const players = team.players.map((item) => item.id === player.id ? { ...item, name: event.target.value } : item)
                        commit({ ...project, [side]: { ...team, players } })
                      }} />
                      <input aria-label={`${team.name} player ${index + 1} number`} placeholder="No number" value={player.number} onChange={(event) => {
                        const players = team.players.map((item) => item.id === player.id ? { ...item, number: event.target.value } : item)
                        commit({ ...project, [side]: { ...team, players } })
                      }} />
                    </div>
                  ))}
                  <button onClick={() => {
                    const players = [...team.players, { id: `${side}-${team.players.length + 1}-${Date.now()}`, name: 'New player', number: '' }]
                    commit({ ...project, [side]: { ...team, players } })
                  }}>Add player</button>
                </div>
              )
            })}
          </div>
          <p className="hint">Leave the number blank for a player in a plain shirt.</p>
          <RulesPanel project={project} onChange={commit} />
          <h2>Set start</h2>
          <p className="hint">Starting slots, first serve, rotation and court ends stay on this page. Later points use the pre-rally rotation from the score.</p>
          <div className="grid-2">
            <label className="field">Near side
              <select value={currentSet.near} onChange={(event) => mutateSet({ ...currentSet, near: event.target.value as Side })}>
                <option value="home">{project.home.name}</option>
                <option value="away">{project.away.name}</option>
              </select>
            </label>
            <label className="field">First serve
              <select value={currentSet.firstServer} onChange={(event) => mutateSet({ ...currentSet, firstServer: event.target.value as Side })}>
                <option value="home">{project.home.name}</option>
                <option value="away">{project.away.name}</option>
              </select>
            </label>
          </div>
          {(['home', 'away'] as Side[]).map((side) => {
            const lineup = side === 'home' ? currentSet.homeLineup : currentSet.awayLineup
            const team = teamOf(project, side)
            return (
              <div key={side}>
                <strong>{team.name} serving order</strong>
                <div className="grid-2">
                  {Array.from({ length: 6 }, (_, index) => (
                    <label className="field" key={`${side}-${index}`}>Slot {index + 1}
                      <select
                        value={lineup[index] ?? ''}
                        onChange={(event) => {
                          const next = [...lineup]
                          next[index] = event.target.value
                          mutateSet(side === 'home' ? { ...currentSet, homeLineup: next } : { ...currentSet, awayLineup: next })
                        }}
                      >
                        {team.players.map((player) => <option key={player.id} value={player.id}>{formatPlayer(player)}</option>)}
                      </select>
                    </label>
                  ))}
                </div>
              </div>
            )
          })}
          {(['home', 'away'] as Side[]).map((side) => {
            const setters = side === 'home' ? currentSet.homeSetters ?? [] : currentSet.awaySetters ?? []
            return (
              <SetterSlots
                key={`${currentSet.id}-${side}-setters`}
                team={teamOf(project, side).name}
                slots={setters}
                onChange={(next) => mutateSet(side === 'home' ? { ...currentSet, homeSetters: next } : { ...currentSet, awaySetters: next })}
              />
            )
          })}
          </fieldset>
        </section>
      ) : null}

      {view === 'backup' ? (
        <section className="backup-panel stack">
          <p>Export the whole project, including scores, timestamps, grades and court locations. Restore replaces the open project.</p>
          <button className="primary" disabled={!exportAllowed} onClick={() => downloadText(`${project.name.replace(/\s+/g, '-').toLowerCase()}.json`, exportProjectJson(project))}>Export project JSON</button>
          <label className="field">Restore project JSON
            <input type="file" accept="application/json,.json" disabled={!canEdit} onChange={(event) => { const file = event.target.files?.[0]; if (file) void restoreFile(file) }} />
          </label>
          {canBackup(session) ? (
            <div className="stack">
              <h2>Club backup</h2>
              <p className="hint">The ZIP keeps events, history and optional film. Accounts and policy stay out of the archive.</p>
              <label className="field">
                <input type="checkbox" checked={includeMedia} onChange={(event) => setIncludeMedia(event.target.checked)} />
                Include media in the ZIP
              </label>
              <button
                onClick={() => {
                  void downloadApiFile(backupUrl(includeMedia), 'behind6-backup.zip').catch(() => setError('Backup needs an admin session and the local server.'))
                }}
              >
                Download backup ZIP
              </button>
              <label className="field">
                <input type="checkbox" checked={restoreReady} onChange={(event) => setRestoreReady(event.target.checked)} />
                I understand restore replaces this club project, history and film
              </label>
              <label className="field">Restore backup ZIP
                <input
                  type="file"
                  accept=".zip,application/zip"
                  disabled={!restoreReady}
                  onChange={(event) => {
                    const file = event.target.files?.[0]
                    if (!file) return
                    void (async () => {
                      try {
                        const restored = await postRestore(file, revisionRef.current)
                        revisionRef.current = restored.revision
                        setProject(restored)
                        setSetId(restored.sets[0]?.id ?? '')
                        setRallyId(null)
                        setDirty(false)
                        setRestoreReady(false)
                        setStatus('Backup restored. Relink film if a set has no playable copy.')
                      } catch (caught) {
                        if (caught instanceof ApiError && caught.status === 409) {
                          setError('The project changed before restore. Reload and try again.')
                          return
                        }
                        setError('That backup could not be restored. The current project was left unchanged.')
                      }
                    })()
                  }}
                />
              </label>
            </div>
          ) : (
            <p className="hint">Full backup and restore stay with an admin.</p>
          )}
          {source === 'api' ? <FootagePanel admin={adminAllowed} revision={project.revision} /> : null}
          <button disabled={!canEdit} onClick={() => { if (!window.confirm('Replace the open match with the sample match?')) return; commit(cloneSample()); setSetId('set-1'); setStatus('Sample reloaded') }}>Reload local sample</button>
          <button onClick={() => void refreshHistory()}>Load edit history</button>
          {inspecting !== null ? <p className="hint">Inspecting revision {inspecting}. Restore writes a new revision and keeps the old ones.</p> : null}
          <HistoryPanel
            revisions={historyRows}
            available={historyAvailable}
            inspecting={inspecting}
            canRestore={canEdit}
            onInspect={(revision) => void inspectRevision(revision)}
            onRestore={(revision) => void restoreRevision(revision)}
          />
        </section>
      ) : null}

      {view === 'tracking' && source === 'api' && canEdit ? (
        <PositionsPanel key={currentSet.id} project={project} currentSet={currentSet} dirty={dirty} />
      ) : null}
      {view === 'tracking' && source === 'api' && canEdit ? (
        <TrackingPanel session={session} project={project} currentSet={currentSet} dirty={dirty} onProject={adoptServerProject} />
      ) : null}
      {view === 'providers' && source === 'api' && session.mode === 'club' && canEdit ? (
        <ProviderPanel session={session} project={project} members={members} dirty={dirty} />
      ) : null}
      {view === 'season' && source === 'api' ? (
        <SeasonPanel session={session} project={project} dirty={dirty} />
      ) : null}

      <footer className="statusbar">
        <span>{status}{dirty ? ' · unsaved edits' : saveNote ? ` · ${saveNote}` : ''}</span>
        {view === 'tracking' || view === 'providers' || view === 'season' ? null : <span>Play Space · frame step arrows · winner 1 or 2 · confirm Enter · undo Z · split S · merge M</span>}
      </footer>
    </div>
  )
}
