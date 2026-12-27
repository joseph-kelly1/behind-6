import { expect, test, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import {
  addMember,
  CLUB_A,
  CLUB_B,
  clubSuiteEnabled,
  DEST_CLUB,
  downloadNamed,
  getHistory,
  getProject,
  getSession,
  openLocalApp,
  openSignedInApp,
  openView,
  scoreboard,
  setupClubUi,
  signIn,
  signOut,
  startFreshServer,
  videoReady,
  waitForSaved,
  withFreshPage,
  writeCorruptZip,
  writeSynthetic,
  zipNames,
} from './club-helpers.ts'

test.skip(!clubSuiteEnabled(), 'Club checks run from e2e/club-run.sh so they do not switch the shared MVP server into club mode.')

async function ensureSignedIn(
  page: Page,
  input: { clubName: string; name: string; password: string },
): Promise<void> {
  const session = await getSession(page)
  if (session.user?.name === input.name && session.club?.name === input.clubName) {
    await openSignedInApp(page)
    return
  }
  await page.goto('/')
  if (await page.getByRole('button', { name: 'Sign out' }).isVisible().catch(() => false)) {
    await signOut(page)
  }
  await signIn(page, input)
}

test.describe.serial('Stage 3 club pilot', () => {
  let sourceBackup = ''
  let sourceScores = { home: '', away: '' }
  let sourceProjectName = ''
  let sourceHistory: Array<{ revision: number; createdAt: string; summary: string }> = []
  let clubBVideoId = ''
  const lakesideProjectName = 'Lakeside isolated match'

  test('local sample survives club setup and asks members to sign in', async ({ page }) => {
    await openLocalApp(page)
    const before = await getProject(page)
    expect(before.sets.length).toBeGreaterThanOrEqual(2)
    expect(before.sets[0]?.videoId).toBeTruthy()
    await expect(page.getByText(/sign ?up|password/i)).toHaveCount(0)

    await setupClubUi(page, {
      clubName: CLUB_A.clubName,
      name: CLUB_A.owner,
      password: CLUB_A.ownerSecret,
    })

    const session = await getSession(page)
    expect(session.mode).toBe('club')
    expect(session.owner).toBeTruthy()
    expect(session.user?.role).toBe('admin')
    const after = await getProject(page)
    expect(after.name).toBe(before.name)
    expect(after.sets[0]?.videoId).toBe(before.sets[0]?.videoId)
    expect(after.sets[0]?.rallies.map((rally) => rally.id)).toEqual(before.sets[0]?.rallies.map((rally) => rally.id))
    sourceProjectName = after.name

    await signOut(page)
    const loggedOut = await page.request.get('/api/project')
    expect(loggedOut.status()).toBe(401)
    await signIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.owner, password: CLUB_A.ownerSecret })
    await expect(page.getByText(after.name)).toBeVisible()
  })

  test('admin adds coach, player and a second officer', async ({ page }) => {
    await ensureSignedIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.owner, password: CLUB_A.ownerSecret })
    await addMember(page, { name: CLUB_A.coach, password: CLUB_A.coachSecret, role: 'coach' })
    await addMember(page, { name: CLUB_A.player, password: CLUB_A.playerSecret, role: 'player' })
    await addMember(page, { name: CLUB_A.secondOfficer, password: CLUB_A.secondSecret, role: 'admin' })
    await expect(page.getByText(`${CLUB_A.owner} · admin · owner`, { exact: true })).toBeVisible()
  })

  test('bulk confirm skips unscored rallies, then stats undo and reload', async ({ page }) => {
    await ensureSignedIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.owner, password: CLUB_A.ownerSecret })
    await openView(page, 'Review')
    await page.locator('.rally-list button').first().click()
    await page.getByRole('button', { name: 'Unconfirm point', exact: true }).click()
    await waitForSaved(page)

    const scoreAfterUnconfirm = await scoreboard(page)
    await openView(page, 'Review')
    await page.locator('video').evaluate((node) => {
      const video = node as HTMLVideoElement
      video.currentTime = 0.4
      video.dispatchEvent(new Event('timeupdate'))
    })
    await expect
      .poll(async () => Number.parseFloat(await page.locator('.transport .hint').innerText()))
      .toBeGreaterThan(0.3)
    await page.getByRole('button', { name: 'Insert rally' }).click()
    await waitForSaved(page)

    const inserted = (await getProject(page)).sets[0]!.rallies.find((rally) => rally.winner === null)
    expect(inserted, 'inserted rally should have no winner').toBeTruthy()

    await page.getByRole('button', { name: 'Select shown' }).click()
    await page.getByRole('button', { name: 'Confirm selected', exact: true }).click()
    await expect(page.locator('.skipped-list')).toContainText('Confirm needs an explicit winner.')
    await expect(page.locator('.skipped-list')).toContainText(inserted!.id)
    await waitForSaved(page)

    const confirmed = await getProject(page)
    const first = confirmed.sets[0]!.rallies.find((rally) => rally.id === 'r1')
    expect(first?.confirmed).toBeTruthy()
    expect(confirmed.sets[0]!.rallies.find((rally) => rally.id === inserted!.id)?.confirmed).toBeFalsy()

    const scoreAfterConfirm = await scoreboard(page)
    expect(Number(scoreAfterConfirm.home) + Number(scoreAfterConfirm.away)).toBeGreaterThan(
      Number(scoreAfterUnconfirm.home) + Number(scoreAfterUnconfirm.away),
    )

    await openView(page, 'Review')
    await page.getByRole('heading', { name: 'Behind 6' }).click()
    await page.keyboard.press('z')
    await waitForSaved(page)
    const undone = await getProject(page)
    expect(undone.sets[0]!.rallies.find((rally) => rally.id === 'r1')?.confirmed).toBeFalsy()

    await page.reload()
    await openSignedInApp(page)
    const reloaded = await getProject(page)
    expect(reloaded.sets[0]!.rallies.find((rally) => rally.id === 'r1')?.confirmed).toBeFalsy()
    const scoreAfterReload = await scoreboard(page)
    expect(scoreAfterReload).toEqual(scoreAfterUnconfirm)

    await openView(page, 'Review')
    await page.locator('.rally-list button').filter({ hasText: 'Rally 2' }).click()
    const r1Button = page.locator('.rally-list button').filter({ hasText: /Rally \d+/ }).nth(1)
    await r1Button.click()
    const current = await getProject(page)
    const r1Index = current.sets[0]!.rallies.findIndex((rally) => rally.id === 'r1')
    await page.locator('.rally-list button').nth(r1Index).click()
    await page.getByRole('button', { name: 'Confirm point', exact: true }).click()
    await waitForSaved(page)
  })

  test('manual review continues with analysis switched off', async ({ page }) => {
    await ensureSignedIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.owner, password: CLUB_A.ownerSecret })
    await openView(page, 'Team')
    const detection = page.getByLabel('Ball detection')
    const suggestions = page.getByLabel('Rally suggestions')
    if (await detection.isChecked()) await detection.click()
    if (await suggestions.isChecked()) await suggestions.click()
    await expect(page.locator('footer.statusbar')).toContainText('Analysis settings saved.')
    const session = await getSession(page)
    expect(session.policy.ballDetection).toBeFalsy()
    expect(session.policy.rallySuggestions).toBeFalsy()

    await openView(page, 'Review')
    await expect(page.getByRole('button', { name: 'Detection off' })).toBeDisabled()
    await expect(page.getByRole('button', { name: 'Suggestions off' })).toBeDisabled()
    await expect(page.getByText('Manual review is on.')).toBeVisible()
    const project = await getProject(page)
    await page.locator('.rally-list button').nth(1).click()
    await page.getByRole('button', { name: `${project.home.name} won` }).click()
    await page.getByRole('button', { name: 'Confirm point', exact: true }).click()
    await waitForSaved(page)

    await openView(page, 'Report')
    await expect(page.getByRole('button', { name: 'Download CSV report' })).toBeEnabled()
    const csvPath = await downloadNamed(page, 'Download CSV report', 'manual-export.csv')
    const csv = readFileSync(csvPath, 'utf8')
    expect(csv).toContain('recordType')
    expect(csv).toContain('rotationTeam')
  })

  test('player can watch and suggest, and cannot save, export or restore', async ({ page }) => {
    await ensureSignedIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.player, password: CLUB_A.playerSecret })
    await openView(page, 'Review')
    await videoReady(page)
    await expect(page.getByRole('button', { name: 'Confirm selected', exact: true })).toBeDisabled()
    await page.locator('.rally-list button').first().click()
    await expect(page.getByRole('button', { name: 'Confirm point', exact: true })).toBeDisabled()
    await page.getByLabel('Correction note').fill('Please recheck the first rally winner.')
    await page.getByRole('button', { name: 'Send correction' }).click()
    await expect(page.getByText('Please recheck the first rally winner.')).toBeVisible()

    await openView(page, 'Report')
    await expect(page.getByRole('button', { name: 'Download CSV report' })).toBeDisabled()
    const exportDenied = await page.request.get('/api/export.csv')
    expect(exportDenied.status()).toBe(403)

    await openView(page, 'Backup')
    await expect(page.getByText('Full backup and restore stay with an admin.')).toBeVisible()
    await expect(page.getByRole('button', { name: 'Download backup ZIP' })).toHaveCount(0)
    const backupDenied = await page.request.get('/api/backup')
    expect(backupDenied.status()).toBe(403)

    const project = await getProject(page)
    const putDenied = await page.request.put('/api/project', { data: project })
    expect(putDenied.status()).toBe(403)
  })

  test('coach can review and export, and cannot manage members or backups', async ({ page }) => {
    await ensureSignedIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.coach, password: CLUB_A.coachSecret })
    await openView(page, 'Team')
    await expect(page.getByRole('heading', { name: 'Members and analysis' })).toHaveCount(0)
    await openView(page, 'Review')
    await page.getByRole('checkbox', { name: 'Select rally 1', exact: true }).check()
    await expect(page.getByRole('button', { name: 'Confirm selected', exact: true })).toBeEnabled()
    await page.locator('.rally-list button').first().click()
    await expect(page.getByText('Please recheck the first rally winner.')).toBeVisible()
    await openView(page, 'Report')
    await expect(page.getByRole('button', { name: 'Download CSV report' })).toBeEnabled()
    const csvPath = await downloadNamed(page, 'Download CSV report', 'coach-export.csv')
    expect(readFileSync(csvPath, 'utf8')).toContain('recordType')
    await openView(page, 'Backup')
    await expect(page.getByText('Full backup and restore stay with an admin.')).toBeVisible()
    const backupDenied = await page.request.get('/api/backup')
    expect(backupDenied.status()).toBe(403)
  })

  test('sign out hides film and sign in restores it', async ({ page }) => {
    await ensureSignedIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.owner, password: CLUB_A.ownerSecret })
    await signOut(page)
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
    await expect(page.locator('video')).toHaveCount(0)
    const denied = await page.request.get('/api/project')
    expect(denied.status()).toBe(401)
    await signIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.owner, password: CLUB_A.ownerSecret })
    await expect(page.getByText(sourceProjectName)).toBeVisible()
    await videoReady(page)
  })

  test('another club cannot read this film, reports or exports', async ({ page, browser }) => {
    await ensureSignedIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.owner, password: CLUB_A.ownerSecret })
    await openView(page, 'Team')
    await page.getByLabel('New club name', { exact: true }).fill(CLUB_B.clubName)
    await page.getByLabel('New club owner', { exact: true }).fill(CLUB_B.owner)
    await page.getByLabel('New club owner secret', { exact: true }).fill(CLUB_B.ownerSecret)
    await page.getByRole('button', { name: 'Create isolated club' }).click()
    await expect(page.locator('footer.statusbar')).toContainText(`Created isolated club ${CLUB_B.clubName}`)
    const stillHere = await getProject(page)
    expect(stillHere.name).toBe(sourceProjectName)

    await withFreshPage(browser, process.env.BEHIND6_E2E_BASE_URL!, async (other) => {
      await other.goto('/')
      await expect(other.getByRole('heading', { name: 'Sign in' })).toBeVisible()
      await signIn(other, { clubName: CLUB_B.clubName, name: CLUB_B.owner, password: CLUB_B.ownerSecret })
      await openView(other, 'Team')
      await other.getByLabel('Match name').fill(lakesideProjectName)
      await waitForSaved(other)
      const clip = writeSynthetic('lakeside-club.mp4')
      await other.locator('label.field', { hasText: 'Import video into a fresh set' }).locator('input').setInputFiles(clip)
      await expect(other.locator('footer.statusbar')).toContainText('Video imported into a fresh set', { timeout: 30_000 })
      await waitForSaved(other)
      const lakeside = await getProject(other)
      expect(lakeside.name).toBe(lakesideProjectName)
      const imported = lakeside.sets.at(-1)
      expect(imported?.videoId).toBeTruthy()
      clubBVideoId = imported!.videoId!

      const harborVideo = await page.request.get(`/api/video/${clubBVideoId}`)
      expect([401, 403, 404]).toContain(harborVideo.status())
      const harborProject = await getProject(page)
      expect(harborProject.name).toBe(sourceProjectName)
      expect(harborProject.name).not.toBe(lakesideProjectName)

      const harborReport = await page.request.get(`/api/match-report?setId=${harborProject.sets[0]!.id}`)
      expect(harborReport.ok()).toBeTruthy()
      const lakesideReport = await other.request.get(`/api/match-report?setId=${lakeside.sets[0]!.id}`)
      expect(lakesideReport.ok()).toBeTruthy()

      const harborCsv = await page.request.get('/api/export.csv')
      expect(harborCsv.ok()).toBeTruthy()
      const lakesideCsv = await other.request.get('/api/export.csv')
      expect(lakesideCsv.ok()).toBeTruthy()
      expect(await harborCsv.text()).not.toEqual(await lakesideCsv.text())
    })

    const clubs = await page.request.get('/api/clubs')
    expect(clubs.ok()).toBeTruthy()
    const clubList = (await clubs.json()) as { clubs: Array<{ id: string; name: string }> }
    const lakesideClub = clubList.clubs.find((club) => club.name === CLUB_B.clubName)
    expect(lakesideClub).toBeTruthy()
    const stolenLogin = await page.request.post('/api/login', {
      data: { clubId: lakesideClub!.id, name: CLUB_A.owner, password: CLUB_A.ownerSecret },
    })
    expect(stolenLogin.status()).toBe(401)
  })

  test('rotation filtered CSV follows the report filter', async ({ page }) => {
    await ensureSignedIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.owner, password: CLUB_A.ownerSecret })
    await openView(page, 'Report')
    await page.getByRole('button', { name: 'Whole match' }).click()
    await page.getByLabel('Rotation filter').selectOption('1')
    await expect(page.getByLabel('Rotation filter')).toHaveValue('1')
    const csvPath = await downloadNamed(page, 'Download CSV report', 'rotation-1.csv')
    const csv = readFileSync(csvPath, 'utf8')
    expect(csv).toMatch(/meta,rotation,1/)
    const unfiltered = await page.request.get('/api/export.csv?rotationTeam=home')
    expect(unfiltered.ok()).toBeTruthy()
    const filtered = await page.request.get('/api/export.csv?rotationTeam=home&rotation=1')
    expect(filtered.ok()).toBeTruthy()
    expect(await filtered.text()).toMatch(/meta,rotation,1/)
    expect(await unfiltered.text()).not.toEqual(await filtered.text())
  })

  test('second officer can sign in, play film and export', async ({ page }) => {
    await ensureSignedIn(page, {
      clubName: CLUB_A.clubName,
      name: CLUB_A.secondOfficer,
      password: CLUB_A.secondSecret,
    })
    await openView(page, 'Review')
    await videoReady(page)
    await page.getByRole('button', { name: 'Play', exact: true }).click()
    await expect
      .poll(async () => page.locator('video').evaluate((node) => (node as HTMLVideoElement).currentTime))
      .toBeGreaterThan(0.05)
    await page.getByRole('button', { name: 'Pause' }).click()
    await page.locator('.rally-list button').nth(2).click()
    await expect(page.locator('.transport .hint')).toBeVisible()
    await openView(page, 'Report')
    const csvPath = await downloadNamed(page, 'Download CSV report', 'officer-b.csv')
    expect(readFileSync(csvPath, 'utf8')).toContain('recordType')
    await openView(page, 'Backup')
    await expect(page.getByRole('button', { name: 'Download backup ZIP' })).toBeVisible()
  })

  test('owner transfers ownership from the Team page', async ({ page }) => {
    await ensureSignedIn(page, { clubName: CLUB_A.clubName, name: CLUB_A.owner, password: CLUB_A.ownerSecret })
    await openView(page, 'Team')
    await page.getByRole('button', { name: `Transfer ownership to ${CLUB_A.secondOfficer}` }).click()
    await expect(page.getByText(`${CLUB_A.secondOfficer} · admin · owner`, { exact: true })).toBeVisible()
    await expect(page.getByText(`${CLUB_A.owner} · admin · owner`, { exact: true })).toHaveCount(0)
    await expect(page.getByText(`${CLUB_A.owner} · admin`, { exact: true })).toBeVisible()
    const session = await getSession(page)
    expect(session.owner).toBeFalsy()
    expect(session.user?.name).toBe(CLUB_A.owner)
    await expect(page.getByRole('button', { name: `Transfer ownership to ${CLUB_A.coach}` })).toHaveCount(0)
  })

  test('new owner revokes a member and that login stops working', async ({ page }) => {
    await ensureSignedIn(page, {
      clubName: CLUB_A.clubName,
      name: CLUB_A.secondOfficer,
      password: CLUB_A.secondSecret,
    })
    const session = await getSession(page)
    expect(session.owner).toBeTruthy()
    await openView(page, 'Team')
    await page.getByRole('button', { name: `Revoke ${CLUB_A.player}` }).click()
    await expect(page.getByText(`${CLUB_A.player} · player · revoked`, { exact: true })).toBeVisible()

    await signOut(page)
    await page.getByLabel('Club', { exact: true }).selectOption({ label: CLUB_A.clubName })
    await page.getByLabel('Member name', { exact: true }).fill(CLUB_A.player)
    await page.getByLabel('Password', { exact: true }).fill(CLUB_A.playerSecret)
    await page.getByRole('button', { name: 'Sign in' }).click()
    await expect(page.getByRole('alert')).toBeVisible()
    await expect(page.getByRole('heading', { name: 'Sign in' })).toBeVisible()
  })

  test('admin downloads a ZIP backup that includes media', async ({ page }) => {
    await ensureSignedIn(page, {
      clubName: CLUB_A.clubName,
      name: CLUB_A.secondOfficer,
      password: CLUB_A.secondSecret,
    })
    sourceScores = await scoreboard(page)
    sourceHistory = await getHistory(page)
    expect(sourceHistory.length).toBeGreaterThan(0)
    await openView(page, 'Backup')
    await page.getByLabel('Include media in the ZIP').check()
    sourceBackup = await downloadNamed(page, 'Download backup ZIP', 'behind6-backup.zip')
    const names = zipNames(sourceBackup)
    expect(names.some((name) => name.endsWith('manifest.json'))).toBeTruthy()
    expect(names.some((name) => name.endsWith('project.json'))).toBeTruthy()
    expect(names.some((name) => name.endsWith('history.json'))).toBeTruthy()
    expect(names.some((name) => name.includes('/media/') || name.startsWith('media/'))).toBeTruthy()
    const project = await getProject(page)
    expect(project.sets[0]?.videoId).toBeTruthy()
  })

  test('corrupt backup is rejected and the current project stays unchanged', async ({ page }) => {
    await ensureSignedIn(page, {
      clubName: CLUB_A.clubName,
      name: CLUB_A.secondOfficer,
      password: CLUB_A.secondSecret,
    })
    const before = await getProject(page)
    const beforeScores = await scoreboard(page)
    await openView(page, 'Backup')
    await page.getByLabel('I understand restore replaces this club project, history and film').check()
    const corrupt = writeCorruptZip()
    await page.locator('label.field', { hasText: 'Restore backup ZIP' }).locator('input[type=file]').setInputFiles(corrupt)
    await expect(page.getByRole('alert')).toContainText('That backup could not be restored. The current project was left unchanged.')
    const after = await getProject(page)
    expect(after.revision).toBe(before.revision)
    expect(after.name).toBe(before.name)
    expect(after.sets[0]?.rallies.map((rally) => rally.id)).toEqual(before.sets[0]?.rallies.map((rally) => rally.id))
    const afterScores = await scoreboard(page)
    expect(afterScores).toEqual(beforeScores)
  })

  test('file picker restore into a fresh install keeps scores, playback and destination rights', async ({ browser }) => {
    test.setTimeout(180_000)
    expect(sourceBackup).toBeTruthy()
    const dest = await startFreshServer()
    try {
      await withFreshPage(browser, dest.baseURL, async (page) => {
        await openLocalApp(page)
        await setupClubUi(page, {
          clubName: DEST_CLUB.clubName,
          name: DEST_CLUB.owner,
          password: DEST_CLUB.ownerSecret,
        })
        await addMember(page, { name: 'Dest Coach', password: 'dest-coach-11', role: 'coach' })
        await openView(page, 'Team')
        const playerExport = page.getByLabel('Player export')
        if (!(await playerExport.isChecked())) await playerExport.click()
        await expect(page.locator('footer.statusbar')).toContainText('Analysis settings saved.')

        const before = await getProject(page)
        const destHistoryBefore = await getHistory(page)
        expect(destHistoryBefore.length).toBeGreaterThan(0)
        await openView(page, 'Backup')
        await page.getByLabel('I understand restore replaces this club project, history and film').check()
        await page.locator('label.field', { hasText: 'Restore backup ZIP' }).locator('input[type=file]').setInputFiles(sourceBackup)
        await expect(page.locator('footer.statusbar')).toContainText('Backup restored.', { timeout: 30_000 })

        const restored = await getProject(page)
        expect(restored.name).toBe(sourceProjectName)
        expect(restored.revision).toBeGreaterThan(before.revision)
        const scores = await scoreboard(page)
        expect(scores).toEqual(sourceScores)
        await openView(page, 'Review')
        await videoReady(page)
        const r1 = restored.sets[0]!.rallies.find((rally) => rally.id === 'r1')
        expect(r1?.start).toBeGreaterThan(1)
        await page.locator('.rally-list button').filter({ hasText: `${r1!.start.toFixed(1)}s` }).first().click()
        await expect
          .poll(async () => {
            const text = await page.locator('.transport .hint').innerText()
            return Number.parseFloat(text)
          })
          .toBeGreaterThan(1)

        const destHistoryAfter = await getHistory(page)
        for (const row of destHistoryBefore) {
          const kept = destHistoryAfter.find((item) => item.revision === row.revision)
          expect(kept, `destination revision ${row.revision} should stay`).toBeTruthy()
          expect(kept?.createdAt).toBe(row.createdAt)
          expect(kept?.summary).toBe(row.summary)
        }
        const unused = [...destHistoryAfter]
        const imported: Array<{ sourceRevision: number; destRevision: number; createdAt: string; summary: string }> = []
        for (const sourceRow of sourceHistory) {
          const index = unused.findIndex(
            (item) => item.createdAt === sourceRow.createdAt && item.summary === sourceRow.summary,
          )
          expect(index, `imported history ${sourceRow.createdAt} ${sourceRow.summary}`).toBeGreaterThanOrEqual(0)
          const match = unused.splice(index, 1)[0]!
          imported.push({
            sourceRevision: sourceRow.revision,
            destRevision: match.revision,
            createdAt: match.createdAt,
            summary: match.summary,
          })
        }
        const remapped = imported.filter((item) => item.destRevision !== item.sourceRevision)
        expect(remapped.length, 'handoff should remap at least one colliding history revision').toBeGreaterThan(0)

        await openView(page, 'Backup')
        await page.getByRole('button', { name: 'Load edit history' }).click()
        await expect(page.getByRole('heading', { name: 'Edit history' })).toBeVisible()
        for (const item of remapped) {
          const opened = await page.request.get(`/api/history/${item.destRevision}`)
          expect(opened.ok(), `GET /api/history/${item.destRevision} failed: ${opened.status()}`).toBeTruthy()
          const snapshot = (await opened.json()) as { name: string }
          expect(snapshot.name).toBeTruthy()
          await page.getByRole('button', { name: new RegExp(`^Revision ${item.destRevision} ·`) }).click()
          await expect(page.locator('footer.statusbar')).toContainText(`Inspecting revision ${item.destRevision}:`)
          await expect(page.getByText(`Inspecting revision ${item.destRevision}. Restore writes a new revision`)).toBeVisible()
        }

        const session = await getSession(page)
        expect(session.club?.name).toBe(DEST_CLUB.clubName)
        expect(session.user?.name).toBe(DEST_CLUB.owner)
        expect(session.owner).toBeTruthy()
        expect(session.policy.playerExport).toBeTruthy()
        await openView(page, 'Team')
        await expect(page.getByText('Dest Coach · coach', { exact: true })).toBeVisible()
        await expect(page.getByText(`${CLUB_A.owner} · admin`, { exact: true })).toHaveCount(0)
        await expect(page.getByText(`${CLUB_A.secondOfficer} · admin`, { exact: true })).toHaveCount(0)
      })
    } finally {
      await dest.stop()
    }
  })
})
