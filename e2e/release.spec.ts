import { expect, test } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'
import {
  CLUB_A,
  addMember,
  downloadNamed,
  getProject,
  getSession,
  openLocalApp,
  setupClubUi,
  signIn,
  signOut,
} from './club-helpers.ts'

const enabled = process.env.BEHIND6_RELEASE_E2E === '1'
test.skip(!enabled, 'Release checks run against an isolated server with BEHIND6_RELEASE_E2E=1.')

test.describe.serial('Stages 4 to 6 release checks', () => {
  let activeProject: Awaited<ReturnType<typeof getProject>>

  test('create an isolated club and record member sessions', async ({ page }) => {
    await openLocalApp(page)
    activeProject = await getProject(page)
    await setupClubUi(page, {
      clubName: CLUB_A.clubName,
      name: CLUB_A.owner,
      password: CLUB_A.ownerSecret,
    })
    await addMember(page, { name: CLUB_A.coach, password: CLUB_A.coachSecret, role: 'coach' })
    await addMember(page, { name: CLUB_A.player, password: CLUB_A.playerSecret, role: 'player' })
    expect((await getProject(page)).name).toBe(activeProject.name)
  })

  test('import both season fixtures, repeat imports, export and restore in another club', async ({ page }) => {
    await page.goto('/')
    await signIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.owner, password: CLUB_A.ownerSecret })
    const fixturesDir = join(process.env.BEHIND6_E2E_ROOT ?? process.cwd(), 'fixtures', 'season')
    const matchAPath = join(fixturesDir, 'tournament-match-a.json')
    const matchBPath = join(fixturesDir, 'tournament-match-b.json')
    const before = await getProject(page)
    await page.getByRole('navigation', { name: 'Main views' }).getByRole('button', { name: 'Season' }).click()
    await expect(page.getByRole('heading', { name: 'Season reports' })).toBeVisible()
    await page.getByLabel('Tournament name').fill('Release Invitational')
    const projectFiles = page.getByLabel('Project JSON files')
    await projectFiles.setInputFiles([matchAPath, matchBPath])
    await expect(page.getByText('2 project files selected.')).toBeVisible()
    await page.getByRole('button', { name: 'Import matches' }).click()
    await expect(page.getByRole('status').filter({ hasText: '2 matches saved. 0 unchanged.' })).toBeVisible()
    expect(await getProject(page)).toEqual(before)

    await projectFiles.setInputFiles([matchAPath, matchBPath])
    await page.getByRole('button', { name: 'Import matches' }).click()
    await expect(page.getByRole('status').filter({ hasText: '0 matches saved. 2 unchanged.' })).toBeVisible()
    expect(await getProject(page)).toEqual(before)

    const bundlePath = await downloadNamed(page, 'Export season bundle', 'release-season.json')
    const importedBundle = JSON.parse(readFileSync(bundlePath, 'utf8')) as Record<string, unknown>
    expect(importedBundle.format).toBe('behind6-season')
    expect((importedBundle.entries as unknown[])).toHaveLength(2)

    const created = await page.request.post('/api/clubs', {
      data: { clubName: 'Release Destination', name: 'Destination Admin', password: 'destination-secret-1' },
    })
    expect(created.status()).toBe(200)
    const destinationId = (await created.json()).id as string
    const destinationLogin = await page.request.post('/api/login', {
      data: { clubId: destinationId, name: 'Destination Admin', password: 'destination-secret-1' },
    })
    expect(destinationLogin.status()).toBe(200)
    await page.reload()
    await expect(page.getByText('server project')).toBeVisible()
    const destinationProject = await getProject(page)
    await page.getByRole('navigation', { name: 'Main views' }).getByRole('button', { name: 'Season' }).click()
    await page.once('dialog', (dialog) => void dialog.accept())
    await page.getByLabel('Restore season bundle').setInputFiles(bundlePath)
    await expect(page.getByRole('status').filter({ hasText: 'Season bundle restored.' })).toBeVisible()
    expect(await getProject(page)).toEqual(destinationProject)
    const restoredSeason = await page.request.get('/api/season')
    expect(restoredSeason.status()).toBe(200)
    expect((await restoredSeason.json()).matchCount).toBe(2)
    expect((await getSession(page)).club?.name).toBe('Release Destination')
  })

  test('tracking stays off by default and evaluates fictional observations without changing score', async ({ page }) => {
    await page.goto('/')
    await signIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.owner, password: CLUB_A.ownerSecret })
    const before = await getProject(page)
    await page.getByRole('navigation', { name: 'Main views' }).getByRole('button', { name: 'Tracking' }).click()
    await expect(page.getByRole('heading', { name: 'Local tracking experiment' })).toBeVisible()
    const playerTracking = page.getByRole('checkbox', { name: 'Player tracking' })
    const jerseyReading = page.getByRole('checkbox', { name: 'Jersey reading' })
    const skillSuggestions = page.getByRole('checkbox', { name: 'Skill suggestions' })
    await expect(playerTracking).not.toBeChecked()
    await expect(jerseyReading).not.toBeChecked()
    await expect(skillSuggestions).not.toBeChecked()
    const evaluate = page.getByRole('button', { name: 'Evaluate observations' })
    await expect(evaluate).toBeDisabled()

    await page.getByRole('button', { name: 'Load fictional example' }).click()
    await expect(page.getByText('Loaded an invented example. It does not contain match film.')).toBeVisible()
    await skillSuggestions.check()
    await expect(page.getByText('Player tracking is off. Skill suggestions are unavailable.')).toBeVisible()
    await expect(evaluate).toBeDisabled()
    await playerTracking.check()
    await expect(playerTracking).toBeChecked()
    await jerseyReading.check()
    await expect(jerseyReading).toBeChecked()
    await expect(evaluate).toBeEnabled()
    await evaluate.click()
    await expect(page.getByText('Evaluation finished. Suggestions remain provisional.')).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Tracks' })).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Skill evaluation' })).toBeVisible()
    expect(await getProject(page)).toEqual(before)
  })

  test('simulated provider needs admin settings and coach grant, then records a receipt', async ({ page }) => {
    await page.goto('/')
    await signIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.owner, password: CLUB_A.ownerSecret })
    const before = await getProject(page)
    await page.getByRole('navigation', { name: 'Main views' }).getByRole('button', { name: 'Providers' }).click()
    await expect(page.getByRole('heading', { name: 'Provider tools' })).toBeVisible()
    const enable = page.getByRole('checkbox', { name: 'Enable simulated provider tools' })
    const summaryTool = page.getByRole('checkbox', { name: 'Match summary' })
    const aggregateStats = page.getByRole('checkbox', { name: 'Aggregate statistics', exact: true })
    await expect(enable).not.toBeChecked()
    await expect(summaryTool).not.toBeChecked()
    await expect(aggregateStats).not.toBeChecked()

    await enable.check()
    await summaryTool.check()
    await aggregateStats.check()
    await page.getByLabel('Match limit in cents').fill('100')
    await page.getByLabel('Tournament limit in cents').fill('100')
    await page.getByLabel('Monthly limit in cents').fill('100')
    await page.getByRole('button', { name: 'Save provider settings' }).click()
    await expect(page.getByText('Provider settings saved.')).toBeVisible()

    await page.getByLabel('Coach to grant').selectOption({ label: CLUB_A.coach })
    await page.getByRole('button', { name: 'Save coach grant' }).click()
    await expect(page.getByText('Coach grant saved.')).toBeVisible()
    await expect(page.getByRole('cell', { name: CLUB_A.coach, exact: true })).toBeVisible()

    await signOut(page)
    await signIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.coach, password: CLUB_A.coachSecret })
    await page.getByRole('navigation', { name: 'Main views' }).getByRole('button', { name: 'Providers' }).click()
    await expect(page.getByRole('heading', { name: 'Provider tools' })).toBeVisible()
    const runCheck = page.getByRole('button', { name: 'Run simulated check' })
    await expect(runCheck).toBeEnabled()
    await runCheck.click()
    await expect(page.getByText(/Simulated check finished\. The adapter made no network request\./)).toBeVisible()
    await expect(page.getByRole('status').filter({ hasText: /Reviewed .* rallies/ })).toBeVisible()
    await expect(page.getByRole('cell', { name: 'complete', exact: true })).toBeVisible()
    await expect(page.locator('.provider-result')).toContainText('Simulated use $0.12.')
    await expect(page.getByRole('cell', { name: '$0.12', exact: true })).toBeVisible()
    expect(await getProject(page)).toEqual(before)
  })

  test('player sessions cannot change tracking, season data or provider settings', async ({ page }) => {
    await page.goto('/')
    await signIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.player, password: CLUB_A.playerSecret })
    expect((await page.request.patch('/api/tracking/settings', {
      data: { enabled: { playerTracking: true } },
    })).status()).toBe(403)
    expect((await page.request.post('/api/tracking/evaluate', {
      data: { id: 'fictional-clean', players: [], lineup: [], frames: [], events: [], labels: [] },
    })).status()).toBe(403)
    expect((await page.request.post('/api/season/import', { data: { imports: [] } })).status()).toBe(403)
    expect((await page.request.post('/api/season/export')).status()).toBe(403)
    expect((await page.request.get('/api/providers/settings')).status()).toBe(403)
    expect((await page.request.post('/api/providers/check', {
      data: { tool: 'summary', setId: activeProject.sets[0]!.id },
    })).status()).toBe(403)
  })
})
