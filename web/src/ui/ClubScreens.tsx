import { useEffect, useState } from 'react'
import type { ClubSummary, Member, Policy, Role, Session } from '../schema.ts'

type LoginProps = {
  clubs: ClubSummary[]
  error: string | null
  onLogin: (input: { clubId: string; name: string; password: string }) => void
}

export function ClubLoginScreen({ clubs, error, onLogin }: LoginProps) {
  const [clubId, setClubId] = useState(clubs[0]?.id ?? '')
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')
  const selectedClub = clubId || clubs[0]?.id || ''

  useEffect(() => {
    if (!clubId && clubs[0]?.id) {
      setClubId(clubs[0].id)
    }
  }, [clubId, clubs])

  return (
    <div className="app">
      <header className="topbar">
        <div className="brand">
          <h1>Behind 6</h1>
          <small>Club film stays private until a member signs in.</small>
        </div>
      </header>
      <section className="team-panel stack" style={{ maxWidth: 420 }}>
        <h2>Sign in</h2>
        {error ? <p className="banner error" role="alert">{error}</p> : null}
        <label className="field">
          Club
          <select aria-label="Club" value={selectedClub} onChange={(event) => setClubId(event.target.value)}>
            {clubs.map((club) => (
              <option key={club.id} value={club.id}>{club.name}</option>
            ))}
          </select>
        </label>
        <label className="field">
          Name
          <input aria-label="Member name" value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        <label className="field">
          Password
          <input aria-label="Password" type="password" value={password} onChange={(event) => setPassword(event.target.value)} />
        </label>
        <button
          className="primary"
          disabled={!selectedClub || !name.trim() || password.length < 8}
          onClick={() => onLogin({ clubId: selectedClub, name: name.trim(), password })}
        >
          Sign in
        </button>
      </section>
    </div>
  )
}

type SetupProps = {
  onSetup: (input: { clubName: string; name: string; password: string }) => void
}

export function ClubSetupPanel({ onSetup }: SetupProps) {
  const [open, setOpen] = useState(false)
  const [clubName, setClubName] = useState('')
  const [name, setName] = useState('')
  const [password, setPassword] = useState('')

  if (!open) {
    return (
      <div className="stack">
        <h2>Club access</h2>
        <p className="hint">This computer is still in local mode. The sample opens with no signup. Protect the install when a second officer needs a private login.</p>
        <button onClick={() => setOpen(true)}>Protect this computer with club access</button>
      </div>
    )
  }

  return (
    <div className="stack">
      <h2>Club access</h2>
      <p className="hint">Setup keeps the current project and film, then asks members to sign in. Use at least 8 characters.</p>
      <label className="field">Club name<input aria-label="Club name" value={clubName} onChange={(event) => setClubName(event.target.value)} /></label>
      <label className="field">Owner name<input aria-label="Owner name" value={name} onChange={(event) => setName(event.target.value)} /></label>
      <label className="field">Owner secret<input aria-label="Owner secret" type="password" value={password} onChange={(event) => setPassword(event.target.value)} /></label>
      <div className="row">
        <button
          className="primary"
          disabled={!clubName.trim() || !name.trim() || password.length < 8}
          onClick={() => onSetup({ clubName: clubName.trim(), name: name.trim(), password })}
        >
          Start club access
        </button>
        <button onClick={() => setOpen(false)}>Keep local mode</button>
      </div>
    </div>
  )
}

type AdminProps = {
  session: Session
  members: Member[]
  onAddMember: (input: { name: string; password: string; role: Role }) => void
  onPatchMember: (id: string, patch: { role?: Role; revoked?: boolean }) => void
  onTransfer: (memberId: string) => void
  onCreateClub: (input: { clubName: string; name: string; password: string }) => void
  onPolicy: (patch: Partial<Policy>) => void
}

export function ClubAdminPanel({ session, members, onAddMember, onPatchMember, onTransfer, onCreateClub, onPolicy }: AdminProps) {
  const [memberName, setMemberName] = useState('')
  const [memberSecret, setMemberSecret] = useState('')
  const [memberRole, setMemberRole] = useState<Role>('player')
  const [clubName, setClubName] = useState('')
  const [ownerName, setOwnerName] = useState('')
  const [ownerSecret, setOwnerSecret] = useState('')
  const policy = session.policy

  return (
    <div className="stack">
      <h2>Members and analysis</h2>
      <p className="hint">
        {session.club ? `${session.club.name} · ` : ''}
        {session.user ? `${session.user.name} · ${session.user.role}` : 'Local owner'}
        {session.owner ? ' · owner' : ''}
      </p>
      <div className="stack">
        {members.map((member) => (
          <div key={member.id} className="row" style={{ flexWrap: 'wrap' }}>
            <span>{member.name} · {member.role}{member.owner ? ' · owner' : ''}{member.revoked ? ' · revoked' : ''}</span>
            <select
              aria-label={`${member.name} role`}
              value={member.role}
              disabled={member.owner || member.revoked}
              onChange={(event) => onPatchMember(member.id, { role: event.target.value as Role })}
            >
              <option value="admin">admin</option>
              <option value="coach">coach</option>
              <option value="player">player</option>
            </select>
            <button disabled={member.owner || member.revoked} onClick={() => onPatchMember(member.id, { revoked: true })}>
              Revoke {member.name}
            </button>
            {session.owner && !member.owner && !member.revoked ? (
              <button onClick={() => onTransfer(member.id)}>Transfer ownership to {member.name}</button>
            ) : null}
          </div>
        ))}
      </div>
      <div className="grid-2">
        <label className="field">New member name<input aria-label="New member name" value={memberName} onChange={(event) => setMemberName(event.target.value)} /></label>
        <label className="field">New member secret<input aria-label="New member secret" type="password" value={memberSecret} onChange={(event) => setMemberSecret(event.target.value)} /></label>
        <label className="field">New member role
          <select aria-label="New member role" value={memberRole} onChange={(event) => setMemberRole(event.target.value as Role)}>
            <option value="player">player</option>
            <option value="coach">coach</option>
            <option value="admin">admin</option>
          </select>
        </label>
      </div>
      <button
        disabled={!memberName.trim() || memberSecret.length < 8}
        onClick={() => {
          onAddMember({ name: memberName.trim(), password: memberSecret, role: memberRole })
          setMemberName('')
          setMemberSecret('')
        }}
      >
        Add member
      </button>
      <h2>Analysis settings</h2>
      <p className="hint">Manual cuts, scoring and reports stay available when both analysis switches are off. Nothing is sent to an outside service.</p>
      {(
        [
          ['ballDetection', 'Ball detection'],
          ['rallySuggestions', 'Rally suggestions'],
          ['playerUpload', 'Player upload'],
          ['playerExport', 'Player export'],
        ] as const
      ).map(([key, label]) => (
        <label key={key} className="field">
          <input
            type="checkbox"
            aria-label={label}
            checked={policy[key]}
            onChange={(event) => onPolicy({ [key]: event.target.checked })}
          />
          {label} {policy[key] ? 'on' : 'off'}
        </label>
      ))}
      <h2>Another club on this computer</h2>
      <p className="hint">A new club starts empty of this project. Your current session stays on {session.club?.name ?? 'this club'}.</p>
      <label className="field">New club name<input aria-label="New club name" value={clubName} onChange={(event) => setClubName(event.target.value)} /></label>
      <label className="field">New club owner<input aria-label="New club owner" value={ownerName} onChange={(event) => setOwnerName(event.target.value)} /></label>
      <label className="field">New club owner secret<input aria-label="New club owner secret" type="password" value={ownerSecret} onChange={(event) => setOwnerSecret(event.target.value)} /></label>
      <button
        disabled={!clubName.trim() || !ownerName.trim() || ownerSecret.length < 8}
        onClick={() => {
          onCreateClub({ clubName: clubName.trim(), name: ownerName.trim(), password: ownerSecret })
          setClubName('')
          setOwnerName('')
          setOwnerSecret('')
        }}
      >
        Create isolated club
      </button>
    </div>
  )
}
