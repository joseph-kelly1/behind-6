import { describe, expect, it } from 'vitest'
import {
  canAdmin,
  canBackup,
  canEditProject,
  canExport,
  canUpload,
  LOCAL_SESSION,
  needsClubLogin,
} from './access.ts'
import type { Session } from '../schema.ts'

function clubSession(role: 'admin' | 'coach' | 'player', policy?: Partial<Session['policy']>): Session {
  return {
    mode: 'club',
    user: { id: 'm1', name: 'Alex', role },
    club: { id: 'c1', name: 'Harbor' },
    owner: role === 'admin',
    policy: {
      ballDetection: true,
      rallySuggestions: true,
      playerUpload: false,
      playerExport: false,
      ...policy,
    },
  }
}

describe('club access', () => {
  it('keeps full rights in local mode', () => {
    expect(canEditProject(LOCAL_SESSION)).toBe(true)
    expect(canAdmin(LOCAL_SESSION)).toBe(true)
    expect(canUpload(LOCAL_SESSION)).toBe(true)
    expect(canExport(LOCAL_SESSION)).toBe(true)
    expect(canBackup(LOCAL_SESSION)).toBe(true)
    expect(needsClubLogin(LOCAL_SESSION)).toBe(false)
  })

  it('lets coaches edit and export while players wait for grants', () => {
    expect(canEditProject(clubSession('coach'))).toBe(true)
    expect(canExport(clubSession('coach'))).toBe(true)
    expect(canAdmin(clubSession('coach'))).toBe(false)
    expect(canBackup(clubSession('coach'))).toBe(false)

    expect(canEditProject(clubSession('player'))).toBe(false)
    expect(canUpload(clubSession('player'))).toBe(false)
    expect(canExport(clubSession('player'))).toBe(false)
    expect(canUpload(clubSession('player', { playerUpload: true }))).toBe(true)
    expect(canExport(clubSession('player', { playerExport: true }))).toBe(true)
  })

  it('asks a logged out club visitor to sign in', () => {
    const loggedOut: Session = {
      mode: 'club',
      user: null,
      club: null,
      owner: false,
      policy: {
        ballDetection: false,
        rallySuggestions: false,
        playerUpload: false,
        playerExport: false,
      },
    }
    expect(needsClubLogin(loggedOut)).toBe(true)
    expect(canEditProject(loggedOut)).toBe(false)
    expect(canExport(loggedOut)).toBe(false)
  })
})
