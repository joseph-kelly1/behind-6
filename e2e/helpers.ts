import { expect, type APIRequestContext, type Page } from '@playwright/test'
import { spawnSync } from 'node:child_process'
import { mkdtempSync, readFileSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

export type Project = {
  version: number
  revision: number
  name: string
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
    complete: boolean
    rallies: Array<{
      id: string
      start: number
      end: number
      winner: 'home' | 'away' | 'replay' | null
      confirmed: boolean
      contacts: Array<{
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
      }>
    }>
  }>
  filters: Array<{ name: string; criteria: Record<string, unknown> }>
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
