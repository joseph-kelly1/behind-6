import { expect, type APIRequestContext, type Page } from '@playwright/test'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

export type Stage2Contact = {
  id: string
  time: number
  team: 'home' | 'away'
  playerId: string | null
  skill: string
  outcome: string
  grade: string
  phase: string
  origin: { x: number; y: number } | null
  end: { x: number; y: number } | null
  nextId: string | null
  assist?: boolean | null
  opportunity?: boolean | null
  controlled?: boolean | null
  disputed?: boolean | null
  participants?: string[] | null
  blockCredit?: string | null
}

export type Stage2Rally = {
  id: string
  start: number
  end: number
  winner: 'home' | 'away' | 'replay' | null
  confirmed: boolean
  cause?: string | null
  contacts: Stage2Contact[]
}

export type Stage2Change = {
  id: string
  rallyId: string
  kind: string
  team?: 'home' | 'away' | null
  slot?: number | null
  playerId?: string | null
  delta?: number | null
  homeScore?: number | null
  awayScore?: number | null
  reason?: string | null
}

export type Project = {
  version: number
  revision: number
  name: string
  rubricVersion?: string | null
  rules?: Record<string, unknown> | null
  home: { name: string; players: Array<{ id: string; name: string; number: string }> }
  away: { name: string; players: Array<{ id: string; name: string; number: string }> }
  sets: Array<{
    id: string
    name: string
    videoId: string | null
    duration: number
    fps: number
    near: 'home' | 'away'
    firstServer: 'home' | 'away'
    homeLineup: string[]
    awayLineup: string[]
    homeRotation: number
    awayRotation: number
    homeSetters?: number[] | null
    awaySetters?: number[] | null
    complete: boolean
    changes?: Stage2Change[] | null
    rallies: Stage2Rally[]
  }>
  filters: Array<{ name: string; criteria: Record<string, unknown> }>
}

export type MatchReport = {
  sets: Array<{
    id: string
    homeScore: number
    awayScore: number
    conflicts: string[]
    complete: boolean
    rows: Array<{
      rallyId: string
      homeScore: number
      awayScore: number
      server: 'home' | 'away'
      homeRotation: number
      awayRotation: number
      near?: 'home' | 'away'
      homeLineup?: string[]
      awayLineup?: string[]
    }>
  }>
  stats: {
    players: Array<Record<string, unknown>>
    teams: Array<Record<string, unknown>>
    partial: boolean
    rubricVersion?: string | null
    rotationTeam?: 'home' | 'away'
    rotation?: number | null
    rotationRows?: Array<{
      rotation: number
      players: Array<Record<string, unknown>>
      teams: Array<Record<string, unknown>>
    }>
  } | null
}

const here = dirname(fileURLToPath(import.meta.url))

export function workDir(): string {
  return process.env.BEHIND6_E2E_WORKDIR || mkdtempSync(join(tmpdir(), 'behind6-e2e-'))
}

export function repoRoot(): string {
  return process.env.BEHIND6_E2E_ROOT || join(here, '..')
}

export async function getProject(request: APIRequestContext): Promise<Project> {
  const response = await request.get('/api/project')
  expect(response.ok(), `GET /api/project failed: ${response.status()}`).toBeTruthy()
  return (await response.json()) as Project
}

export async function putProject(request: APIRequestContext, project: Project): Promise<Project> {
  const response = await request.put('/api/project', { data: project })
  expect(response.ok(), `PUT /api/project failed: ${response.status()} ${await response.text()}`).toBeTruthy()
  return (await response.json()) as Project
}

export async function getMatchReport(
  request: APIRequestContext,
  query: { setId?: string; rotationTeam?: 'home' | 'away'; rotation?: number } = {},
): Promise<MatchReport> {
  const params = new URLSearchParams()
  if (query.setId) params.set('setId', query.setId)
  params.set('rotationTeam', query.rotationTeam ?? 'home')
  if (query.rotation) params.set('rotation', String(query.rotation))
  const response = await request.get(`/api/match-report?${params.toString()}`)
  expect(response.ok(), `GET /api/match-report failed: ${response.status()} ${await response.text()}`).toBeTruthy()
  return (await response.json()) as MatchReport
}

export async function getHistory(request: APIRequestContext): Promise<{
  revisions: Array<{ revision: number; createdAt: string; summary: string }>
}> {
  const response = await request.get('/api/history')
  expect(response.ok(), `GET /api/history failed: ${response.status()}`).toBeTruthy()
  return (await response.json()) as { revisions: Array<{ revision: number; createdAt: string; summary: string }> }
}

export async function loadProject(request: APIRequestContext, project: Project): Promise<Project> {
  const current = await getProject(request)
  const body = structuredClone(project)
  body.revision = current.revision
  return putProject(request, body)
}

export function writeFullMatchJson(): string {
  const output = join(workDir(), 'full-match.json')
  const python = process.env.BEHIND6_E2E_PYTHON || 'python3'
  const result = spawnSync(
    python,
    ['-c', 'from fixtures.full_match import full_match_project; import json,sys; json.dump(full_match_project(), open(sys.argv[1], "w"))', output],
    { encoding: 'utf8', cwd: repoRoot() },
  )
  if (result.status !== 0) {
    throw new Error(`Could not write full match fixture: ${result.stderr || result.stdout}`)
  }
  return output
}

export function teamStat(stats: NonNullable<MatchReport['stats']>, team: 'home' | 'away'): Record<string, unknown> {
  const row = stats.teams.find((item) => item.team === team)
  expect(row, `missing ${team} team row`).toBeTruthy()
  return row!
}

export function playerStat(
  stats: NonNullable<MatchReport['stats']>,
  team: 'home' | 'away',
  playerId: string | null,
): Record<string, unknown> {
  const row = stats.players.find((item) => item.team === team && item.playerId === playerId)
  expect(row, `missing player ${team} ${playerId}`).toBeTruthy()
  return row!
}

function serveContact(id: string, time: number, team: 'home' | 'away', playerId: string): Stage2Contact {
  return {
    id,
    time,
    team,
    playerId,
    skill: 'serve',
    outcome: 'play',
    grade: '',
    phase: 'serve',
    origin: null,
    end: null,
    nextId: null,
  }
}

export function controlledScorebook(sample: Project): Project {
  const videoId = sample.sets[0]?.videoId ?? null
  const duration = sample.sets[0]?.duration ?? 60
  const fps = sample.sets[0]?.fps ?? 30
  const winners: Array<'home' | 'away' | 'replay'> = [
    'away',
    'home',
    'away',
    'home',
    'away',
    'home',
    'home',
    'home',
    'home',
    'home',
    'home',
    'home',
    'home',
    'home',
    'home',
    'away',
    'away',
    'away',
    'away',
    'away',
    'away',
    'away',
    'away',
    'away',
    'home',
    'replay',
    'home',
  ]
  const set1Rallies: Stage2Rally[] = winners.map((winner, index) => {
    const start = 2 + index * 1.5
    return {
      id: `sb-a-r${index + 1}`,
      start,
      end: start + 1.2,
      winner,
      confirmed: true,
      cause: winner === 'replay' ? 'unknown' : 'kill',
      contacts: [serveContact(`sb-a-c${index + 1}`, start + 0.2, 'home', 'h1')],
    }
  })
  const set2Rallies: Stage2Rally[] = [
    {
      id: 'sb-b-r1',
      start: 2,
      end: 4,
      winner: 'away',
      confirmed: true,
      cause: 'ace',
      contacts: [
        {
          ...serveContact('sb-b-c1', 2.2, 'away', 'a1'),
          outcome: 'ace',
        },
      ],
    },
    {
      id: 'sb-b-r2',
      start: 8,
      end: 11,
      winner: 'home',
      confirmed: true,
      cause: 'kill',
      contacts: [
        serveContact('sb-b-c2', 8.2, 'away', 'a1'),
        {
          id: 'sb-b-c3',
          time: 9.1,
          team: 'home',
          playerId: 'h2',
          skill: 'attack',
          outcome: 'kill',
          grade: '',
          phase: 'reception',
          origin: null,
          end: null,
          nextId: null,
        },
      ],
    },
    {
      id: 'sb-b-r3',
      start: 14,
      end: 17,
      winner: 'home',
      confirmed: true,
      cause: 'kill',
      contacts: [
        serveContact('sb-b-c4', 14.2, 'home', 'h2'),
        {
          id: 'sb-b-c5',
          time: 15.4,
          team: 'home',
          playerId: 'h5',
          skill: 'attack',
          outcome: 'kill',
          grade: '',
          phase: 'transition',
          origin: null,
          end: null,
          nextId: null,
        },
      ],
    },
  ]
  return {
    version: 1,
    revision: sample.revision,
    name: 'Controlled two set scorebook',
    rubricVersion: 'club-1',
    home: sample.home,
    away: sample.away,
    sets: [
      {
        id: 'sb-set-1',
        name: 'Set 1',
        videoId,
        duration,
        fps,
        near: 'home',
        firstServer: 'home',
        homeLineup: sample.sets[0]!.homeLineup,
        awayLineup: sample.sets[0]!.awayLineup,
        homeRotation: 1,
        awayRotation: 1,
        complete: true,
        changes: [],
        rallies: set1Rallies,
      },
      {
        id: 'sb-set-2',
        name: 'Set 2',
        videoId,
        duration,
        fps,
        near: 'away',
        firstServer: 'away',
        homeLineup: sample.sets[0]!.homeLineup,
        awayLineup: sample.sets[0]!.awayLineup,
        homeRotation: 1,
        awayRotation: 1,
        complete: true,
        changes: [
          {
            id: 'sb-b-sw1',
            rallyId: 'sb-b-r2',
            kind: 'switch',
            reason: 'mid set change of ends',
          },
          {
            id: 'sb-b-cp1',
            rallyId: 'sb-b-r2',
            kind: 'checkpoint',
            homeScore: 0,
            awayScore: 1,
            reason: 'scorebook check',
          },
        ],
        rallies: set2Rallies,
      },
    ],
    filters: [],
  }
}

export function independentSkillCounts(project: Project, setId?: string) {
  const counts = {
    home: blankSkillCounts(),
    away: blankSkillCounts(),
  }
  for (const set of project.sets) {
    if (setId && set.id !== setId) continue
    for (const rally of set.rallies) {
      if (!rally.confirmed || (rally.winner !== 'home' && rally.winner !== 'away')) continue
      counts[rally.winner].points += 1
      for (const contact of rally.contacts) {
        if (contact.team !== 'home' && contact.team !== 'away') continue
        addSkill(counts[contact.team], contact)
      }
    }
  }
  return counts
}

function blankSkillCounts() {
  return {
    points: 0,
    attacks: 0,
    kills: 0,
    attackErrors: 0,
    serves: 0,
    aces: 0,
    serveErrors: 0,
    receptions: 0,
    sets: 0,
    assists: 0,
    digs: 0,
    solos: 0,
    blockAssists: 0,
  }
}

function addSkill(row: ReturnType<typeof blankSkillCounts>, contact: Stage2Contact) {
  const outcome = (contact.outcome || '').toLowerCase()
  if (contact.skill === 'attack') {
    row.attacks += 1
    if (outcome === 'kill') row.kills += 1
    else if (outcome === 'error') row.attackErrors += 1
  } else if (contact.skill === 'serve') {
    row.serves += 1
    if (outcome === 'ace') row.aces += 1
    else if (outcome === 'error') row.serveErrors += 1
  } else if (contact.skill === 'reception') {
    row.receptions += 1
  } else if (contact.skill === 'set') {
    row.sets += 1
    if (contact.assist === true) row.assists += 1
  } else if (contact.skill === 'dig' && (outcome === 'dig' || outcome === 'play' || contact.controlled === true)) {
    row.digs += 1
  } else if (contact.skill === 'block') {
    if (contact.blockCredit === 'solo') row.solos += 1
    else if (contact.blockCredit === 'assist') row.blockAssists += 1
  }
}

export async function resetSample(request: APIRequestContext, sample: Project): Promise<Project> {
  const current = await getProject(request)
  const body = structuredClone(sample)
  body.revision = current.revision
  const saved = await putProject(request, body)
  const again = await getProject(request)
  expect(again.sets).toHaveLength(sample.sets.length)
  expect(again.sets[0]?.rallies.map((rally) => rally.id)).toEqual(sample.sets[0]?.rallies.map((rally) => rally.id))
  expect(again.sets[0]?.rallies[0]?.winner).toBe(sample.sets[0]?.rallies[0]?.winner)
  expect(again.sets[0]?.rallies[0]?.confirmed).toBe(sample.sets[0]?.rallies[0]?.confirmed)
  return saved
}

export async function waitForSaved(page: Page): Promise<void> {
  await expect(page.locator('footer.statusbar')).toContainText(/Saved revision \d+|Saved in this browser/, {
    timeout: 20_000,
  })
  await expect(page.locator('footer.statusbar')).not.toContainText('unsaved edits')
}

export async function openApp(page: Page): Promise<void> {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Behind 6' })).toBeVisible()
  await expect(page.getByText('server project')).toBeVisible()
}

export async function openView(page: Page, name: 'Review' | 'Court' | 'Report' | 'Team' | 'Backup'): Promise<void> {
  await page.getByRole('navigation', { name: 'Main views' }).getByRole('button', { name }).click()
}

export function writeSynthetic(kind: 'cfr' | 'vfr', filename: string): string {
  const output = join(workDir(), filename)
  const python = process.env.BEHIND6_E2E_PYTHON || 'python3'
  const result = spawnSync(python, [join(here, 'make_synthetic.py'), kind, output], {
    encoding: 'utf8',
    cwd: repoRoot(),
  })
  if (result.status !== 0) {
    throw new Error(`Could not write ${kind} clip: ${result.stderr || result.stdout}`)
  }
  return output
}

export function writeProposal(intervals: Array<{ start: number; end: number }>, filename = 'proposal.json'): string {
  const output = join(workDir(), filename)
  writeFileSync(output, JSON.stringify({ intervals }, null, 2))
  return output
}

export async function videoState(page: Page): Promise<{
  currentTime: number
  duration: number
  paused: boolean
  readyState: number
  videoWidth: number
  error: string | null
}> {
  return page.locator('video').evaluate((node) => {
    const video = node as HTMLVideoElement
    return {
      currentTime: video.currentTime,
      duration: video.duration,
      paused: video.paused,
      readyState: video.readyState,
      videoWidth: video.videoWidth,
      error: video.error ? video.error.message : null,
    }
  })
}

export async function clickPlay(page: Page): Promise<void> {
  await page.getByRole('button', { name: 'Play', exact: true }).click()
}

export async function seekPlayhead(page: Page, time: number): Promise<void> {
  await page.locator('video').evaluate((node, next) => {
    const video = node as HTMLVideoElement
    video.pause()
    video.currentTime = next
    video.dispatchEvent(new Event('timeupdate'))
  }, time)
  await expect
    .poll(async () => {
      const text = await page.locator('.transport .hint').innerText()
      const shown = Number.parseFloat(text)
      return Math.abs(shown - time)
    })
    .toBeLessThan(0.08)
}

export async function waitForVideo(page: Page): Promise<void> {
  const video = page.locator('video')
  await expect(video).toBeVisible()
  await expect
    .poll(async () => {
      const state = await videoState(page)
      return state.readyState >= 1 && state.duration > 0 && state.videoWidth > 0 && !state.error
    }, { timeout: 20_000 })
    .toBeTruthy()
}

export function comparableProject(project: Project) {
  return {
    name: project.name,
    home: project.home,
    away: project.away,
    filters: project.filters,
    sets: project.sets.map((set) => ({
      id: set.id,
      name: set.name,
      duration: set.duration,
      fps: set.fps,
      near: set.near,
      firstServer: set.firstServer,
      homeLineup: set.homeLineup,
      awayLineup: set.awayLineup,
      complete: set.complete,
      rallies: set.rallies.map((rally) => ({
        id: rally.id,
        start: rally.start,
        end: rally.end,
        winner: rally.winner,
        confirmed: rally.confirmed,
        contacts: rally.contacts.map((contact) => ({
          id: contact.id,
          time: contact.time,
          team: contact.team,
          playerId: contact.playerId,
          skill: contact.skill,
          outcome: contact.outcome,
          grade: contact.grade,
          phase: contact.phase,
          origin: contact.origin,
          end: contact.end,
          nextId: contact.nextId,
        })),
      })),
    })),
  }
}

export function readJson(path: string): unknown {
  return JSON.parse(readFileSync(path, 'utf8')) as unknown
}
