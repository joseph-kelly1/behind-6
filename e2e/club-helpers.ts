import { expect, type Browser, type Page } from '@playwright/test'
import { spawn, spawnSync, type ChildProcess } from 'node:child_process'
import { mkdtempSync, writeFileSync } from 'node:fs'
import { createServer } from 'node:net'
import { tmpdir } from 'node:os'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

export type ClubProject = {
  revision: number
  name: string
  home: { name: string }
  away: { name: string }
  sets: Array<{
    id: string
    name: string
    videoId: string | null
    rallies: Array<{
      id: string
      start: number
      end: number
      winner: 'home' | 'away' | 'replay' | null
      confirmed: boolean
    }>
  }>
}

export type ClubSession = {
  mode: 'local' | 'club'
  user: null | { id: string; name: string; role: string }
  club: null | { id: string; name: string }
  owner: boolean
  policy: {
    ballDetection: boolean
    rallySuggestions: boolean
    playerUpload: boolean
    playerExport: boolean
  }
}

export type FreshServer = {
  baseURL: string
  dataDir: string
  port: number
  stop: () => Promise<void>
}

const here = dirname(fileURLToPath(import.meta.url))

export const CLUB_A = {
  clubName: 'Harbor Club',
  owner: 'Officer Avery',
  ownerSecret: 'harbor-owner-1',
  coach: 'Coach Casey',
  coachSecret: 'harbor-coach-1',
  player: 'Player Quinn',
  playerSecret: 'harbor-player-1',
  secondOfficer: 'Officer Blair',
  secondSecret: 'harbor-admin-2',
}

export const CLUB_B = {
  clubName: 'Lakeside Club',
  owner: 'Officer Drew',
  ownerSecret: 'lakeside-owner-1',
}

export const DEST_CLUB = {
  clubName: 'Incoming Desk',
  owner: 'Officer Remy',
  ownerSecret: 'incoming-owner-1',
}

export function workDir(): string {
  return process.env.BEHIND6_E2E_WORKDIR || mkdtempSync(join(tmpdir(), 'behind6-club-e2e-'))
}

export function repoRoot(): string {
  return process.env.BEHIND6_E2E_ROOT || join(here, '..')
}

export function clubSuiteEnabled(): boolean {
  return process.env.BEHIND6_CLUB_E2E === '1'
}

export async function waitForSaved(page: Page): Promise<void> {
  await expect(page.locator('footer.statusbar')).toContainText(/Saved revision \d+|Saved in this browser/, {
    timeout: 20_000,
  })
  await expect(page.locator('footer.statusbar')).not.toContainText('unsaved edits')
}

export async function openLocalApp(page: Page): Promise<void> {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Behind 6' })).toBeVisible()
  await expect(page.getByText('server project')).toBeVisible()
}

export async function openSignedInApp(page: Page): Promise<void> {
  await page.goto('/')
  await expect(page.getByRole('heading', { name: 'Behind 6' })).toBeVisible()
  await expect(page.getByText('server project')).toBeVisible({ timeout: 20_000 })
}

export async function openView(page: Page, name: 'Review' | 'Court' | 'Report' | 'Team' | 'Backup'): Promise<void> {
  await page.getByRole('navigation', { name: 'Main views' }).getByRole('button', { name }).click()
}

export async function getSession(page: Page): Promise<ClubSession> {
  const response = await page.request.get('/api/session')
  expect(response.ok(), `GET /api/session failed: ${response.status()}`).toBeTruthy()
  return (await response.json()) as ClubSession
}

export async function getProject(page: Page): Promise<ClubProject> {
  const response = await page.request.get('/api/project')
  expect(response.ok(), `GET /api/project failed: ${response.status()} ${await response.text()}`).toBeTruthy()
  return (await response.json()) as ClubProject
}

export type HistoryRow = {
  revision: number
  createdAt: string
  summary: string
}

export async function getHistory(page: Page): Promise<HistoryRow[]> {
  const response = await page.request.get('/api/history')
  expect(response.ok(), `GET /api/history failed: ${response.status()} ${await response.text()}`).toBeTruthy()
  const body = (await response.json()) as { revisions: HistoryRow[] }
  return body.revisions
}

export async function setupClubUi(
  page: Page,
  input: { clubName: string; name: string; password: string },
): Promise<void> {
  await openView(page, 'Team')
  await page.getByRole('button', { name: 'Protect this computer with club access' }).click()
  await page.getByLabel('Club name', { exact: true }).fill(input.clubName)
  await page.getByLabel('Owner name', { exact: true }).fill(input.name)
  await page.getByLabel('Owner secret', { exact: true }).fill(input.password)
  await page.getByRole('button', { name: 'Start club access' }).click()
  await expect(page.getByText('server project')).toBeVisible({ timeout: 20_000 })
  await expect(page.locator('header.topbar')).toContainText(input.clubName)
  await expect(page.locator('header.topbar')).toContainText(input.name)
}

export async function signOut(page: Page): Promise<void> {
  await page.getByRole('button', { name: 'Sign out' }).click()
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
}

export async function signIn(
  page: Page,
  input: { clubName: string; name: string; password: string },
): Promise<void> {
  await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  await page.getByLabel('Club', { exact: true }).selectOption({ label: input.clubName })
  await page.getByLabel('Member name', { exact: true }).fill(input.name)
  await page.getByLabel('Password', { exact: true }).fill(input.password)
  await page.getByRole('button', { name: 'Sign in' }).click()
  await expect(page.getByText('server project')).toBeVisible({ timeout: 20_000 })
  await expect(page.locator('header.topbar')).toContainText(input.name)
}

export async function addMember(
  page: Page,
  input: { name: string; password: string; role: 'admin' | 'coach' | 'player' },
): Promise<void> {
  await openView(page, 'Team')
  await page.getByLabel('New member name', { exact: true }).fill(input.name)
  await page.getByLabel('New member secret', { exact: true }).fill(input.password)
  await page.getByLabel('New member role', { exact: true }).selectOption(input.role)
  await page.getByRole('button', { name: 'Add member' }).click()
  await expect(page.getByText(`${input.name} · ${input.role}`, { exact: true })).toBeVisible()
}

export async function downloadNamed(page: Page, buttonName: string, filename: string): Promise<string> {
  const pending = page.waitForEvent('download')
  await page.getByRole('button', { name: buttonName }).click()
  const download = await pending
  const target = join(workDir(), filename)
  await download.saveAs(target)
  return target
}

export function writeSynthetic(filename: string): string {
  const output = join(workDir(), filename)
  const python = process.env.BEHIND6_E2E_PYTHON || 'python3'
  const result = spawnSync(python, [join(here, 'make_synthetic.py'), 'cfr', output], {
    encoding: 'utf8',
    cwd: repoRoot(),
  })
  if (result.status !== 0) {
    throw new Error(`Could not write synthetic clip: ${result.stderr || result.stdout}`)
  }
  return output
}

export function zipNames(path: string): string[] {
  const python = process.env.BEHIND6_E2E_PYTHON || 'python3'
  const result = spawnSync(
    python,
    ['-c', 'import zipfile,sys; print("\\n".join(zipfile.ZipFile(sys.argv[1]).namelist()))', path],
    { encoding: 'utf8' },
  )
  if (result.status !== 0) {
    throw new Error(`Could not read ZIP: ${result.stderr || result.stdout}`)
  }
  return result.stdout.split('\n').map((line) => line.trim()).filter(Boolean)
}

export function writeCorruptZip(filename = 'corrupt-backup.zip'): string {
  const output = join(workDir(), filename)
  writeFileSync(output, Buffer.from('this is not a behind 6 backup archive'))
  return output
}

export async function videoReady(page: Page): Promise<void> {
  const video = page.locator('video')
  await expect(video).toBeVisible()
  await expect
    .poll(async () => {
      return video.evaluate((node) => {
        const item = node as HTMLVideoElement
        return item.readyState >= 1 && item.duration > 0 && item.videoWidth > 0 && !item.error
      })
    }, { timeout: 20_000 })
    .toBeTruthy()
}

export async function scoreboard(page: Page): Promise<{ home: string; away: string }> {
  await openView(page, 'Report')
  const home = await page.locator('.scoreboard strong').nth(0).innerText()
  const away = await page.locator('.scoreboard strong').nth(1).innerText()
  return { home, away }
}

function freePort(): Promise<number> {
  return new Promise((resolve, reject) => {
    const server = createServer()
    server.listen(0, '127.0.0.1', () => {
      const address = server.address()
      if (!address || typeof address === 'string') {
        server.close()
        reject(new Error('Could not allocate a loopback port'))
        return
      }
      const port = address.port
      server.close((error) => {
        if (error) reject(error)
        else resolve(port)
      })
    })
  })
}

async function waitForSession(baseURL: string, logPath: string): Promise<void> {
  const deadline = Date.now() + 90_000
  let last = ''
  while (Date.now() < deadline) {
    try {
      const response = await fetch(`${baseURL}/api/session`)
      if (response.ok) return
      last = `status ${response.status}`
    } catch (error) {
      last = error instanceof Error ? error.message : String(error)
    }
    await new Promise((resolve) => setTimeout(resolve, 400))
  }
  throw new Error(`Fresh server did not become ready: ${last}. Log: ${logPath}`)
}

export async function startFreshServer(): Promise<FreshServer> {
  const dataDir = mkdtempSync(join(tmpdir(), 'behind6-club-dest-'))
  const port = await freePort()
  if (port === 8000) {
    throw new Error('Refusing default port 8000 for the destination install')
  }
  const root = repoRoot()
  const python = process.env.BEHIND6_E2E_PYTHON || join(root, '.venv/bin/python')
  const logPath = join(workDir(), `dest-${port}.log`)
  const child: ChildProcess = spawn(
    python,
    ['-m', 'uvicorn', 'server.main:app', '--host', '127.0.0.1', '--port', String(port)],
    {
      cwd: root,
      env: { ...process.env, BEHIND6_DATA: dataDir },
      stdio: ['ignore', 'pipe', 'pipe'],
    },
  )
  const chunks: Buffer[] = []
  child.stdout?.on('data', (chunk) => chunks.push(Buffer.from(chunk)))
  child.stderr?.on('data', (chunk) => chunks.push(Buffer.from(chunk)))
  const baseURL = `http://127.0.0.1:${port}`
  try {
    await waitForSession(baseURL, logPath)
  } catch (error) {
    child.kill('SIGTERM')
    writeFileSync(logPath, Buffer.concat(chunks))
    throw error
  }
  writeFileSync(logPath, Buffer.concat(chunks))
  return {
    baseURL,
    dataDir,
    port,
    stop: async () => {
      if (!child.killed) {
        child.kill('SIGTERM')
      }
      await new Promise((resolve) => {
        child.once('exit', resolve)
        setTimeout(resolve, 2000)
      })
    },
  }
}

export async function withFreshPage(browser: Browser, baseURL: string, run: (page: Page) => Promise<void>): Promise<void> {
  const context = await browser.newContext({ baseURL, acceptDownloads: true })
  const page = await context.newPage()
  try {
    await run(page)
  } finally {
    await context.close()
  }
}
