import { expect, test, type Page } from '@playwright/test'
import { join } from 'node:path'
import {
  clickPlay,
  comparableProject,
  getProject,
  openApp,
  openView,
  readJson,
  resetSample,
  seekPlayhead,
  videoState,
  waitForSaved,
  waitForVideo,
  workDir,
  writeProposal,
  writeSynthetic,
  type Project,
} from './helpers.ts'

let sample: Project

test.beforeAll(async ({ request }) => {
  sample = structuredClone(await getProject(request))
})

test.beforeEach(async ({ request, page }) => {
  await page.waitForTimeout(400)
  await resetSample(request, sample)
  await openApp(page)
  const live = await getProject(request)
  expect(live.sets).toHaveLength(sample.sets.length)
  expect(live.sets[0]?.rallies).toHaveLength(sample.sets[0]!.rallies.length)
})

test.afterEach(async ({ page }) => {
  await page.waitForTimeout(500)
})

async function selectRally(page: Page, index: number): Promise<void> {
  await openView(page, 'Review')
  await page.locator('.rally-list button').nth(index).click()
}

async function selectRallyById(page: Page, project: Project, rallyId: string): Promise<void> {
  const index = project.sets[0]!.rallies.findIndex((rally) => rally.id === rallyId)
  expect(index).toBeGreaterThanOrEqual(0)
  await selectRally(page, index)
}

async function confirmCurrent(page: Page): Promise<void> {
  const confirm = page.getByRole('button', { name: 'Confirm point', exact: true })
  if (await confirm.isEnabled()) {
    await confirm.click()
  }
}

function field(page: Page, label: string) {
  return page.locator('label.field').filter({ hasText: new RegExp(`^${label}`) })
}

function verifiedTotalsTable(page: Page) {
  return page.locator('h2', { hasText: 'Verified totals' }).locator('xpath=following::table[1]')
}

test('01 clean install opens the sample without signup', async ({ page, request }) => {
  const project = await getProject(request)
  expect(project.home.players.length).toBeGreaterThanOrEqual(6)
  expect(project.away.players.length).toBeGreaterThanOrEqual(6)
  expect(project.sets).toHaveLength(2)
  expect(project.sets[0]?.near).not.toBe(project.sets[1]?.near)
  expect(project.sets[0]?.rallies.length).toBeGreaterThanOrEqual(10)
  expect(project.sets[0]?.videoId).toBeTruthy()

  await expect(page.getByText(project.name)).toBeVisible()
  await expect(page.getByRole('button', { name: new RegExp(`${project.sets[0]?.name}.*near`) })).toBeVisible()
  await expect(page.getByRole('button', { name: new RegExp(`${project.sets[1]?.name}.*near`) })).toBeVisible()
  await expect(page.getByText(/sign ?up|log ?in|password/i)).toHaveCount(0)
  await expect(page.locator('.rally-list button')).toHaveCount(project.sets[0]!.rallies.length)

  await openView(page, 'Team')
  await expect(page.getByLabel('Home team')).toHaveValue(project.home.name)
  await expect(page.getByLabel('Away team')).toHaveValue(project.away.name)
  await expect(page.getByLabel(`${project.home.name} player 1 name`)).toHaveValue(project.home.players[0]!.name)
})

test('02 sample and imported film play and seek to contacts', async ({ page, request }) => {
  await waitForVideo(page)
  const before = await videoState(page)
  expect(before.duration).toBeGreaterThan(50)

  await clickPlay(page)
  await expect.poll(async () => (await videoState(page)).paused).toBeFalsy()
  await expect
    .poll(async () => (await videoState(page)).currentTime, { timeout: 10_000 })
    .toBeGreaterThan(before.currentTime + 0.25)
  await page.getByRole('button', { name: 'Pause', exact: true }).click()
  await expect.poll(async () => (await videoState(page)).paused).toBeTruthy()

  const rally = sample.sets[0]!.rallies[2]!
  const contact = rally.contacts.find((item) => item.skill === 'dig') ?? rally.contacts[0]!
  await selectRally(page, 2)
  await expect.poll(async () => Math.abs((await videoState(page)).currentTime - rally.start)).toBeLessThan(0.25)

  await page.getByRole('button', { name: new RegExp(`${contact.time.toFixed(2)}s · ${contact.skill}`) }).click()
  await expect.poll(async () => Math.abs((await videoState(page)).currentTime - contact.time)).toBeLessThan(0.25)

  const steppedFrom = (await videoState(page)).currentTime
  await page.getByRole('button', { name: 'Next frame' }).click()
  await expect.poll(async () => (await videoState(page)).currentTime).toBeGreaterThan(steppedFrom)

  const timing = await request.get(`/api/video/${sample.sets[0]!.videoId}/timing`)
  expect(timing.ok()).toBeTruthy()
  const timingBody = (await timing.json()) as { times: number[]; duration: number; fps: number }
  expect(timingBody.times.length).toBeGreaterThan(100)
  const contactFrame = timingBody.times.reduce(
    (best, value, index) => (Math.abs(value - contact.time) < Math.abs(timingBody.times[best]! - contact.time) ? index : best),
    0,
  )
  expect(Math.abs(timingBody.times[contactFrame]! - contact.time)).toBeLessThan(0.08)

  const playback = await request.get(`/api/video/${sample.sets[0]!.videoId}`, {
    headers: { Range: 'bytes=0-31' },
  })
  expect(playback.status()).toBe(206)

  const cfr = writeSynthetic('cfr', 'import-cfr.mp4')
  await page.locator('label.field', { hasText: 'Import video into a fresh set' }).locator('input').setInputFiles(cfr)
  await expect(page.getByRole('button', { name: /Set 3/ })).toBeVisible({ timeout: 30_000 })
  await waitForSaved(page)
  await waitForVideo(page)
  const imported = await getProject(request)
  expect(imported.sets.length).toBe(sample.sets.length + 1)
  const fresh = imported.sets.at(-1)!
  expect(fresh.videoId).toBeTruthy()
  expect(fresh.videoId).not.toBe(sample.sets[0]!.videoId)
  await clickPlay(page)
  await expect
    .poll(async () => (await videoState(page)).currentTime, { timeout: 10_000 })
    .toBeGreaterThan(0.2)
})

test('02 variable frame rate import keeps source times', async ({ page, request }) => {
  const vfr = writeSynthetic('vfr', 'import-vfr.mp4')
  await page.locator('label.field', { hasText: 'Import video into a fresh set' }).locator('input').setInputFiles(vfr)
  await expect(page.getByRole('button', { name: /Set 3/ })).toBeVisible({ timeout: 30_000 })
  await waitForSaved(page)
  const project = await getProject(request)
  const fresh = project.sets.at(-1)!
  expect(fresh.videoId).toBeTruthy()
  const timing = await request.get(`/api/video/${fresh.videoId}/timing`)
  expect(timing.ok()).toBeTruthy()
  const body = (await timing.json()) as { times: number[]; duration: number }
  expect(body.times.length).toBeGreaterThan(10)
  const gaps = body.times.slice(1).map((value, index) => value - body.times[index]!)
  const uniqueGaps = new Set(gaps.map((gap) => gap.toFixed(3)))
  expect(uniqueGaps.size).toBeGreaterThan(1)

  await waitForVideo(page)
  await page.getByRole('button', { name: 'Next frame' }).click()
  const afterStep = (await videoState(page)).currentTime
  const nearest = body.times.reduce((best, value) => (Math.abs(value - afterStep) < Math.abs(best - afterStep) ? value : best), body.times[0]!)
  expect(Math.abs(afterStep - nearest)).toBeLessThan(0.08)

  const source = await request.get(`/api/video/${fresh.videoId}`)
  expect(source.ok()).toBeTruthy()
  expect((await source.body()).byteLength).toBeGreaterThan(1000)
})

test('03 manual timeline split undo winner and reload persistence', async ({ page, request }) => {
  await page.getByRole('button', { name: 'Detection on' }).click()
  await expect(page.getByRole('button', { name: 'Detection off' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Run local detector' })).toBeDisabled()

  const rally = sample.sets[0]!.rallies[0]!
  await selectRally(page, 0)
  await waitForVideo(page)
  const splitAt = (rally.start + rally.end) / 2
  await seekPlayhead(page, splitAt)

  const rallyCount = await page.locator('.rally-list button').count()
  await page.getByRole('button', { name: 'Split' }).click()
  await expect(page.locator('.rally-list button')).toHaveCount(rallyCount + 1)
  await waitForSaved(page)

  await page.keyboard.press('z')
  await expect(page.locator('.rally-list button')).toHaveCount(rallyCount)
  await waitForSaved(page)

  await selectRally(page, 0)
  await seekPlayhead(page, splitAt)
  await page.getByRole('button', { name: 'Split' }).click()
  await expect(page.locator('.rally-list button')).toHaveCount(rallyCount + 1)

  await page.locator('.rally-list button').filter({ hasText: /open/ }).first().click()
  await page.getByRole('button', { name: `${sample.away.name} won` }).click()
  await confirmCurrent(page)
  await waitForSaved(page)

  const edited = await getProject(request)
  expect(edited.sets[0]!.rallies.length).toBe(sample.sets[0]!.rallies.length + 1)
  const splitRight = edited.sets[0]!.rallies.find((item) => item.winner === 'away' && !sample.sets[0]!.rallies.some((original) => original.id === item.id))
  expect(splitRight, 'split rally should keep the marked winner').toBeTruthy()
  expect(splitRight?.confirmed).toBeTruthy()

  await page.reload()
  await openApp(page)
  await expect(page.locator('.rally-list button')).toHaveCount(rallyCount + 1)
  await expect(page.locator('.rally-list button').filter({ hasText: /away · confirmed/ }).first()).toBeVisible()

  const proposal = writeProposal([
    { start: 2.0, end: 5.4 },
    { start: 6.2, end: 7.4 },
  ])
  const detection = page.getByRole('button', { name: /Detection o(n|ff)/ })
  if ((await detection.innerText()) === 'Detection on') {
    await detection.click()
  }
  await expect(page.getByRole('button', { name: 'Detection off' })).toBeVisible()
  await page.locator('label.field', { hasText: 'Import starter proposals' }).locator('input').setInputFiles(proposal)
  await expect(page.getByRole('alert')).toContainText(/Detection is off|Suggestions need/)
  await page.getByRole('button', { name: 'Detection off' }).click()
  const rerunProposal = writeProposal([
    { start: 2.0, end: 5.4 },
    { start: 6.3, end: 7.5 },
  ], 'proposal-rerun.json')
  await page.locator('label.field', { hasText: 'Import starter proposals' }).locator('input').setInputFiles(rerunProposal)
  await expect(page.locator('.rally-list button')).toHaveCount(rallyCount + 2, { timeout: 20_000 })
  await waitForSaved(page)
  const afterSuggest = await getProject(request)
  const kept = afterSuggest.sets[0]!.rallies.find((item) => item.id === splitRight!.id)
  expect(kept?.winner).toBe('away')
  expect(kept?.confirmed).toBeTruthy()
})

test('04 lineup slots, side out rotation and replay', async ({ page, request }) => {
  const project = await getProject(request)
  await openView(page, 'Team')
  await expect(page.getByText(`${project.home.name} serving order`)).toBeVisible()
  await expect(page.getByLabel('Slot 1').first()).toBeVisible()
  await expect(page.locator('label.field', { hasText: 'Slot 6' })).toHaveCount(2)
  await expect(page.getByLabel('First serve')).toHaveValue(project.sets[0]!.firstServer)
  await expect(page.getByLabel('Near side')).toHaveValue(project.sets[0]!.near)

  const report = await request.get(`/api/report?setId=${project.sets[0]!.id}`)
  expect(report.ok()).toBeTruthy()
  const body = (await report.json()) as {
    rows: Array<{ rallyId: string; homeScore: number; awayScore: number; server: string; homeRotation: number; awayRotation: number }>
    homeScore: number
    awayScore: number
  }
  const replayIndex = project.sets[0]!.rallies.findIndex((rally) => rally.winner === 'replay')
  expect(replayIndex).toBeGreaterThanOrEqual(0)
  const replayRow = body.rows[replayIndex]!
  const nextRow = body.rows[replayIndex + 1]!
  expect(nextRow.homeScore).toBe(replayRow.homeScore)
  expect(nextRow.awayScore).toBe(replayRow.awayScore)
  expect(nextRow.homeRotation).toBe(replayRow.homeRotation)
  expect(nextRow.awayRotation).toBe(replayRow.awayRotation)
  expect(nextRow.server).toBe(replayRow.server)

  const sideOutIndex = project.sets[0]!.rallies.findIndex((rally, index) => {
    if (index === 0 || rally.winner === 'replay' || !rally.winner) return false
    const previous = body.rows[index]!
    return rally.winner !== previous.server
  })
  expect(sideOutIndex).toBeGreaterThan(0)
  const before = body.rows[sideOutIndex]!
  const after = body.rows[sideOutIndex + 1]
  if (after) {
    if (before.server === 'home') {
      expect(after.awayRotation).toBe(before.awayRotation === 6 ? 1 : before.awayRotation + 1)
    } else {
      expect(after.homeRotation).toBe(before.homeRotation === 6 ? 1 : before.homeRotation + 1)
    }
  }

  await openView(page, 'Report')
  await expect(page.getByText('set score')).toBeVisible()
  await expect(page.locator('.scoreboard strong').nth(0)).toHaveText(String(body.homeScore))
  await expect(page.locator('.scoreboard strong').nth(1)).toHaveText(String(body.awayScore))
  await expect(page.locator('table').first().locator('tbody tr')).toHaveCount(project.sets[0]!.rallies.length)
})

test('05 select a path, move a linked dig, map court corners', async ({ page, request }) => {
  const project = await getProject(request)
  const rally = project.sets[0]!.rallies.find((item) =>
    item.contacts.some((contact) => contact.skill === 'attack' && contact.nextId && item.contacts.some((other) => other.id === contact.nextId && other.skill === 'dig')),
  )
  expect(rally, 'sample needs a linked attack and dig').toBeTruthy()
  const attack = rally!.contacts.find((contact) => contact.skill === 'attack' && contact.nextId && rally!.contacts.some((other) => other.id === contact.nextId && other.skill === 'dig'))!
  const dig = rally!.contacts.find((contact) => contact.id === attack.nextId)!

  await openView(page, 'Court')
  await page.getByLabel('Path skill').selectOption('attack')
  const path = page.locator(`[data-contact="${attack.id}"]`)
  await expect(path).toBeVisible()
  await path.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: 'Review' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('.inspector')).toContainText(attack.skill)

  await selectRallyById(page, project, rally!.id)
  await page.getByRole('button', { name: new RegExp(`${dig.time.toFixed(2)}s · dig`) }).click()
  await page.getByRole('button', { name: 'Place origin' }).click()
  await expect(page.getByRole('button', { name: 'Editing court' })).toBeVisible()
  const court = page.getByRole('group', { name: 'Volleyball court with editable paths' })
  const box = await court.boundingBox()
  expect(box).toBeTruthy()
  await court.click({ position: { x: box!.width * 0.42, y: box!.height * 0.55 } })
  await waitForSaved(page)

  const moved = await getProject(request)
  const movedRally = moved.sets[0]!.rallies.find((item) => item.id === rally!.id)!
  const movedAttack = movedRally.contacts.find((contact) => contact.id === attack.id)!
  const movedDig = movedRally.contacts.find((contact) => contact.id === dig.id)!
  expect(movedDig.origin).toBeTruthy()
  expect(movedAttack.end?.x).toBeCloseTo(movedDig.origin!.x, 5)
  expect(movedAttack.end?.y).toBeCloseTo(movedDig.origin!.y, 5)
  expect(movedDig.origin!.x).not.toBeCloseTo(dig.origin!.x, 2)

  const calibrate = await request.post('/api/calibrate', {
    data: {
      corners: [
        [50, 475],
        [910, 475],
        [700, 130],
        [260, 130],
      ],
      point: [50, 475],
    },
  })
  expect(calibrate.ok(), await calibrate.text()).toBeTruthy()
  const mapped = (await calibrate.json()) as { x: number; y: number }
  expect(mapped.x).toBeCloseTo(0, 1)
  expect(mapped.y).toBeCloseTo(0, 1)

  const far = await request.post('/api/calibrate', {
    data: {
      corners: [
        [50, 475],
        [910, 475],
        [700, 130],
        [260, 130],
      ],
      point: [700, 130],
    },
  })
  const farMapped = (await far.json()) as { x: number; y: number }
  expect(farMapped.x).toBeCloseTo(9, 1)
  expect(farMapped.y).toBeCloseTo(18, 1)
})

test('05 pointer overlap lists matching plays and seeks the chosen rally', async ({ page, request }) => {
  const project = await getProject(request)
  const set = project.sets[0]!
  const rally = set.rallies.find((item) => item.id === 'r2')
  const attack = rally?.contacts.find((contact) => contact.id === 'c8')
  expect(rally, 'sample needs rally 2').toBeTruthy()
  expect(attack?.origin, 'sample needs rally 2 attack c8').toBeTruthy()

  await openView(page, 'Court')
  await page.getByLabel('Path skill').selectOption('attack')
  const court = page.getByRole('group', { name: 'Volleyball court with editable paths' })
  const box = await court.boundingBox()
  expect(box).toBeTruthy()

  const origin = attack!.origin!
  const end = rally!.contacts.find((contact) => contact.id === attack!.nextId)?.origin ?? attack!.end
  expect(end).toBeTruthy()
  const startSvg = { x: 70 + (origin.y / 18) * 540, y: 55 + (origin.x / 9) * 270 }
  const endSvg = { x: 70 + (end!.y / 18) * 540, y: 55 + (end!.x / 9) * 270 }
  const mid = { x: (startSvg.x + endSvg.x) / 2, y: (startSvg.y + endSvg.y) / 2 }
  await court.click({
    position: {
      x: (mid.x / 680) * box!.width,
      y: (mid.y / 380) * box!.height,
    },
  })

  const chooser = page.getByRole('list', { name: 'Matching plays' })
  await expect(chooser).toBeVisible()
  await expect(chooser.getByRole('button', { name: /Rally 2 · 10.40s · attack/ })).toBeVisible()
  await expect(chooser.getByRole('button', { name: /Rally 9 · 51.50s · attack/ })).toBeVisible()
  await chooser.getByRole('button', { name: /Rally 2 · 10.40s · attack/ }).click()

  await expect(page.getByRole('button', { name: 'Review' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('.inspector')).toContainText('10.40s · attack')
  await waitForVideo(page)
  await expect.poll(async () => Math.abs((await videoState(page)).currentTime - rally!.start)).toBeLessThan(0.25)
})

test('06 verified stats ignore a lone serve and update after a kill correction', async ({ page, request }) => {
  const live = await getProject(request)
  await openView(page, 'Report')
  const serverRow = verifiedTotalsTable(page).locator('tbody tr').filter({ hasText: live.home.players[0]!.name })
  const acesBefore = Number(await serverRow.locator('td').nth(6).innerText())

  await openView(page, 'Review')
  await waitForVideo(page)
  await seekPlayhead(page, 6.1)
  await page.getByRole('button', { name: 'Insert rally' }).click()
  await expect(page.locator('.rally-list button')).toHaveCount(live.sets[0]!.rallies.length + 1)
  await page.locator('.rally-list button').filter({ hasText: /open/ }).first().click()
  await field(page, 'Add contact').locator('select').selectOption('serve')
  await field(page, 'Outcome').locator('select').selectOption('play')
  await page.getByRole('button', { name: `${live.home.name} won` }).click()
  await confirmCurrent(page)
  await waitForSaved(page)

  await openView(page, 'Report')
  const acesAfterLone = Number(
    await verifiedTotalsTable(page).locator('tbody tr').filter({ hasText: live.home.players[0]!.name }).locator('td').nth(6).innerText(),
  )
  expect(acesAfterLone).toBe(acesBefore)

  const afterInsert = await getProject(request)
  const killRally = afterInsert.sets[0]!.rallies.find((rally) =>
    rally.contacts.some((contact) => contact.skill === 'attack' && contact.outcome === 'kill' && contact.team === 'home'),
  )!
  const kill = killRally.contacts.find((contact) => contact.skill === 'attack' && contact.outcome === 'kill' && contact.team === 'home')!
  const hitter = afterInsert.home.players.find((player) => player.id === kill.playerId)
  await openView(page, 'Report')
  const hitterRow = hitter
    ? verifiedTotalsTable(page).locator('tbody tr').filter({ hasText: hitter.name })
    : verifiedTotalsTable(page).locator('tbody tr').filter({ hasText: 'Unknown' }).first()
  const killsBefore = Number(await hitterRow.locator('td').nth(2).innerText())

  await selectRallyById(page, afterInsert, killRally.id)
  await page.getByRole('button', { name: new RegExp(`${kill.time.toFixed(2)}s · attack`) }).click()
  await field(page, 'Outcome').locator('select').selectOption('error')
  await page.getByRole('button', { name: `${afterInsert.home.name} won` }).click()
  await confirmCurrent(page)
  await waitForSaved(page)

  await openView(page, 'Report')
  const row = hitter
    ? verifiedTotalsTable(page).locator('tbody tr').filter({ hasText: hitter.name })
    : verifiedTotalsTable(page).locator('tbody tr').filter({ hasText: 'Unknown' }).first()
  await expect(row.locator('td').nth(2)).toHaveText(String(killsBefore - 1))
  const errorsAfter = Number(await row.locator('td').nth(3).innerText())
  expect(errorsAfter).toBeGreaterThan(0)

  const report = await request.get(`/api/report?setId=${afterInsert.sets[0]!.id}`)
  const stats = ((await report.json()) as { stats: Array<{ playerId: string | null; kills: number; errors: number; aces: number }> }).stats
  const line = stats.find((item) => item.playerId === kill.playerId)
  expect(line?.kills).toBe(killsBefore - 1)
})

test('07 named filter keeps one clip for two matching attacks and downloads a reel', async ({ page, request }) => {
  const live = await getProject(request)
  const rally = live.sets[0]!.rallies.find((item) =>
    item.contacts.some((contact) => contact.team === 'home' && contact.skill === 'attack'),
  )!
  await selectRallyById(page, live, rally.id)
  await field(page, 'Add contact').locator('select').selectOption('attack')
  await expect(page.locator('.event-list button').filter({ hasText: /attack/ })).toHaveCount(
    rally.contacts.filter((contact) => contact.skill === 'attack').length + 1,
  )
  await field(page, 'Team').locator('select').selectOption('home')
  await field(page, 'Outcome').locator('select').selectOption('kill')
  await page.getByRole('button', { name: `${live.home.name} won` }).click()
  await confirmCurrent(page)
  await waitForSaved(page)

  await openView(page, 'Report')
  await page.locator('.report-panel label.field').filter({ hasText: /^Name/ }).locator('input').fill('Two home attacks')
  await page.locator('.report-panel label.field').filter({ hasText: /^Team/ }).locator('select').selectOption('home')
  await page.locator('.report-panel label.field').filter({ hasText: /^Skill/ }).locator('select').selectOption('attack')
  await page.locator('.report-panel label.field').filter({ hasText: /^Outcome/ }).locator('select').selectOption('kill')
  await page.getByRole('button', { name: 'Save filter' }).click()
  await waitForSaved(page)
  await expect(page.getByRole('button', { name: 'Two home attacks' })).toBeVisible()
  await expect(page.getByText(/Two contacts in one rally still make one clip/)).toBeVisible()

  const watchButtons = page.getByRole('button', { name: /Watch rally/ })
  const watchCount = await watchButtons.count()
  expect(watchCount).toBeGreaterThan(0)
  const starts = await watchButtons.allTextContents()
  expect(new Set(starts).size).toBe(starts.length)

  const saved = await getProject(request)
  expect(saved.filters.some((filter) => filter.name === 'Two home attacks')).toBeTruthy()
  const edited = saved.sets[0]!.rallies.find((item) => item.id === rally.id)!
  const homeAttacks = edited.contacts.filter((contact) => contact.team === 'home' && contact.skill === 'attack' && contact.outcome === 'kill')
  expect(homeAttacks.length).toBeGreaterThanOrEqual(2)

  await page.getByRole('button', { name: 'Download player reel' }).click()
  await expect(page.getByRole('link', { name: 'Download reel' })).toBeVisible({ timeout: 60_000 })
  await expect(page.getByRole('link', { name: 'Download manifest' })).toBeVisible()

  const reelHref = await page.getByRole('link', { name: 'Download reel' }).getAttribute('href')
  const manifestHref = await page.getByRole('link', { name: 'Download manifest' }).getAttribute('href')
  expect(reelHref).toBeTruthy()
  expect(manifestHref).toBeTruthy()
  const reel = await request.get(reelHref!)
  const manifest = await request.get(manifestHref!)
  expect(reel.ok(), await reel.text()).toBeTruthy()
  expect(manifest.ok()).toBeTruthy()
  expect((await reel.body()).byteLength).toBeGreaterThan(1000)
  const manifestBody = (await manifest.json()) as { rallyIds?: string[]; clips?: Array<{ rallyIds: string[] }> }
  const ids = manifestBody.rallyIds ?? manifestBody.clips?.flatMap((clip) => clip.rallyIds) ?? []
  expect(ids.filter((id) => id === rally.id).length).toBeLessThanOrEqual(1)
  expect(ids).toContain(rally.id)

  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('link', { name: 'Download reel' }).click(),
  ])
  const downloadPath = join(workDir(), 'confirmed-reel.mp4')
  await download.saveAs(downloadPath)
  expect(download.suggestedFilename()).toMatch(/reel|mp4/i)
})

test('08 complete the set and roundtrip project JSON', async ({ page, request }) => {
  const live = await getProject(request)
  expect(live.sets[0]!.rallies.map((rally) => rally.id)).toEqual(sample.sets[0]!.rallies.map((rally) => rally.id))
  const report = await request.get(`/api/report?setId=${sample.sets[0]!.id}`)
  const scores = (await report.json()) as { homeScore: number; awayScore: number }

  await openView(page, 'Report')
  await field(page, `Scorebook ${sample.home.name}`).locator('input').fill(String(scores.homeScore))
  await field(page, `Scorebook ${sample.away.name}`).locator('input').fill(String(scores.awayScore))
  await page.getByRole('button', { name: 'Complete set after score check' }).click()
  await expect(page.getByText('This set is marked complete.')).toBeVisible()
  await waitForSaved(page)

  const digRally = sample.sets[0]!.rallies.find((rally) => rally.contacts.some((contact) => contact.skill === 'dig'))
  if (digRally) {
    const dig = digRally.contacts.find((contact) => contact.skill === 'dig')!
    await selectRallyById(page, sample, digRally.id)
    await page.getByRole('button', { name: new RegExp(`${dig.time.toFixed(2)}s · dig`) }).click()
    await field(page, 'Grade').locator('input').fill('2')
    await waitForSaved(page)
  }

  const beforeExport = await getProject(request)
  await openView(page, 'Backup')
  const [download] = await Promise.all([
    page.waitForEvent('download'),
    page.getByRole('button', { name: 'Export project JSON' }).click(),
  ])
  const exportPath = join(workDir(), 'project-export.json')
  await download.saveAs(exportPath)
  const exported = readJson(exportPath) as Project
  expect(comparableProject(exported)).toEqual(comparableProject(beforeExport))

  await openView(page, 'Team')
  await page.getByLabel('Match name').fill('Temporary blank overwrite')
  await waitForSaved(page)

  await openView(page, 'Backup')
  await page.locator('label.field', { hasText: 'Restore project JSON' }).locator('input').setInputFiles(exportPath)
  await expect(page.getByText(/Project restored from JSON/)).toBeVisible()
  await waitForSaved(page)
  await expect(page.locator('header.topbar')).toContainText(beforeExport.name)

  const restored = await getProject(request)
  expect(comparableProject(restored)).toEqual(comparableProject(beforeExport))
  expect(restored.sets[0]!.complete).toBeTruthy()
  if (digRally) {
    const restoredDig = restored.sets[0]!.rallies.find((rally) => rally.id === digRally.id)!.contacts.find((contact) => contact.skill === 'dig')
    expect(restoredDig?.grade).toBe('2')
    expect(restoredDig?.origin).toEqual(
      beforeExport.sets[0]!.rallies.find((rally) => rally.id === digRally.id)!.contacts.find((contact) => contact.skill === 'dig')?.origin,
    )
  }
})

test('reload persistence keeps a court edit after a fresh browser load', async ({ page, request }) => {
  await selectRally(page, 0)
  const contact = sample.sets[0]!.rallies[0]!.contacts[0]!
  await page.getByRole('button', { name: new RegExp(`${contact.time.toFixed(2)}s · ${contact.skill}`) }).click()
  await field(page, 'Grade').locator('input').fill('persist-grade')
  await waitForSaved(page)
  await page.reload()
  await openApp(page)
  const project = await getProject(request)
  expect(project.sets[0]!.rallies[0]!.contacts[0]!.grade).toBe('persist-grade')
  await selectRally(page, 0)
  await expect(field(page, 'Grade').locator('input')).toHaveValue('persist-grade')
})
