import type { Policy, Session } from '../schema.ts'

export const LOCAL_POLICY: Policy = {
  ballDetection: true,
  rallySuggestions: true,
  playerUpload: true,
  playerExport: true,
}

export const LOGGED_OUT_POLICY: Policy = {
  ballDetection: false,
  rallySuggestions: false,
  playerUpload: false,
  playerExport: false,
}

export const LOCAL_SESSION: Session = {
  mode: 'local',
  user: null,
  club: null,
  owner: true,
  policy: LOCAL_POLICY,
}

export function isLocalMode(session: Session): boolean {
  return session.mode === 'local'
}

export function isLoggedIn(session: Session): boolean {
  return session.mode === 'local' || session.user !== null
}

export function canEditProject(session: Session): boolean {
  if (session.mode === 'local') {
    return true
  }
  const role = session.user?.role
  return role === 'admin' || role === 'coach'
}

export function canAdmin(session: Session): boolean {
  return session.mode === 'local' || session.user?.role === 'admin'
}

export function canUpload(session: Session): boolean {
  if (session.mode === 'local') {
    return true
  }
  if (!session.user) {
    return false
  }
  if (session.user.role === 'admin' || session.user.role === 'coach') {
    return true
  }
  return session.policy.playerUpload
}

export function canExport(session: Session): boolean {
  if (session.mode === 'local') {
    return true
  }
  if (!session.user) {
    return false
  }
  if (session.user.role === 'admin' || session.user.role === 'coach') {
    return true
  }
  return session.policy.playerExport
}

export function canBackup(session: Session): boolean {
  return canAdmin(session) && isLoggedIn(session)
}

export function canSavePlaylist(session: Session): boolean {
  return isLoggedIn(session)
}

export function canSuggestCorrection(session: Session): boolean {
  return session.mode === 'club' && session.user !== null
}

export function canReviewCorrections(session: Session): boolean {
  return canEditProject(session) && session.mode === 'club'
}

export function needsClubLogin(session: Session): boolean {
  return session.mode === 'club' && session.user === null
}
