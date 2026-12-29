import { expect, test, type Page } from '@playwright/test'
import {
  controlledScorebook,
  getHistory,
  getMatchReport,
  getProject,
  independentSkillCounts,
  loadProject,
  openApp,
  openView,
  playerStat,
  readJson,
  resetSample,
  teamStat,
  videoState,
  waitForSaved,
  waitForVideo,
  writeFullMatchJson,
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
})

test.afterEach(async ({ request, page }) => {
  await resetSample(request, sample)
  await page.waitForTimeout(300)
})

function field(page: Page, label: string) {
  return page.locator('label.field').filter({ hasText: new RegExp(`^${label}`) })
}

function rotationTable(page: Page) {
  return page.locator('table').filter({ has: page.getByRole('button', { name: 'Rotation', exact: true }) })
}

function playerTable(page: Page) {
  return page.locator('table').filter({ has: page.getByRole('columnheader', { name: 'Pass +' }) })
}

function walkTable(page: Page) {
  return page.locator('table').filter({ has: page.getByRole('columnheader', { name: 'Home rot' }) })
}

async function rotationOrder(page: Page): Promise<number[]> {
  const cells = rotationTable(page).locator('tbody tr td:first-child')
  const values = await cells.allTextContents()
  return values.map((value) => Number(value.trim()))
}

async function openReport(page: Page): Promise<void> {
  await openView(page, 'Report')
  await expect(page.getByRole('heading', { name: 'Rotation stats' })).toBeVisible()
  await expect(playerTable(page).locator('tbody tr').first()).toBeVisible()
}

async function selectRally(page: Page, index: number): Promise<void> {
  await openView(page, 'Review')
  await page.locator('.rally-list button').nth(index).click()
}

test('reviewer can make, remove and persist dated lineup changes while legacy records stay inert', async ({ page, request }) => {
  const project = await getProject(request)
  await selectRally(page, 0)
  await expect(page.getByRole('button', { name: 'Switch sides' })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Add checkpoint' })).toBeVisible()
  await expect(page.getByRole('button', { name: `${project.home.name} +1` })).toBeVisible()
  await expect(page.getByRole('button', { name: `Sanction ${project.home.name}` })).toBeVisible()
  await page.getByLabel('Lineup team').selectOption('home')
  await page.getByLabel('Lineup change type').selectOption('substitution')
  await page.getByLabel('Lineup slot').selectOption('1')
  await page.getByLabel('Lineup player').selectOption(project.home.players[6]!.id)
  await page.getByRole('button', { name: 'Add lineup change' }).click()
  await expect(page.locator('.lineup-strip')).toContainText(project.home.players[6]!.name)
  await expect(page.getByText(/Substitute · home slot 1/)).toBeVisible()
  await waitForSaved(page)
  const persisted = await getProject(request)
  expect(persisted.sets[0]!.changes?.some((change) => change.lineupVersion === 1 && change.kind === 'substitution')).toBe(true)
  await page.reload()
  await openApp(page)
  await selectRally(page, 1)
  await page.getByLabel('Lineup change type').selectOption('return')
  await page.getByLabel('Lineup slot').selectOption('1')
  await page.getByLabel('Lineup player').selectOption(project.home.players[6]!.id)
  await page.getByRole('button', { name: 'Add lineup change' }).click()
  await expect(page.locator('.lineup-strip')).toContainText(`1. #${project.home.players[0]!.number} ${project.home.players[0]!.name}`)
  await expect(page.locator('.lineup-strip')).not.toContainText(project.home.players[6]!.name)

  await page.getByLabel('Lineup change type').selectOption('libero')
  await page.getByLabel('Lineup slot').selectOption('5')
  await page.getByLabel('Lineup player').selectOption(project.home.players[6]!.id)
  await page.getByRole('button', { name: 'Add lineup change' }).click()
  await expect(page.locator('.lineup-strip')).toContainText(`5. #${project.home.players[6]!.number} ${project.home.players[6]!.name}`)
  await page.getByLabel('Lineup change type').selectOption('return')
  await page.getByLabel('Lineup slot').selectOption('5')
  await page.getByLabel('Lineup player').selectOption(project.home.players[6]!.id)
  await page.getByRole('button', { name: 'Add lineup change' }).click()
  await expect(page.locator('.lineup-strip')).toContainText(`5. #${project.home.players[4]!.number} ${project.home.players[4]!.name}`)
  await page.getByLabel('Lineup change type').selectOption('substitution')
  await page.getByLabel('Lineup slot').selectOption('2')
  await page.getByLabel('Lineup player').selectOption(project.home.players[6]!.id)
  await page.getByRole('button', { name: 'Add lineup change' }).click()
  const removeButton = page.getByRole('button', { name: /Remove lineup change/ }).last()
  await expect(removeButton).toBeVisible()
  await removeButton.click()
  await expect(page.locator('.lineup-strip')).not.toContainText(`2. #${project.home.players[6]!.number} ${project.home.players[6]!.name}`)
  await waitForSaved(page)

  const edited = structuredClone(project)
  edited.sets[0]!.changes = [
    { id: 'sub-keep', rallyId: 'r2', kind: 'substitution', team: 'home', slot: 1, playerId: 'h7' },
    { id: 'lib-keep', rallyId: 'r2', kind: 'libero', team: 'home', slot: 5, playerId: 'h7' },
  ]
  await loadProject(request, edited)
  await openApp(page)
  await selectRally(page, 1)
  await expect(page.locator('.lineup-strip')).toContainText(`1. #${project.home.players[0]!.number} ${project.home.players[0]!.name}`)
  await expect(page.locator('.lineup-strip')).not.toContainText(project.home.players[6]!.name)
  const report = await getMatchReport(request, { setId: project.sets[0]!.id })
  const row = report.sets[0]!.rows.find((item) => item.rallyId === 'r2')
  expect(row?.homeLineup).toEqual(project.sets[0]!.homeLineup)
})

test('side out is credited before rotation advances and replay does not advance', async ({ page, request }) => {
  const project = await getProject(request)
  const report = await getMatchReport(request, { setId: project.sets[0]!.id })
  const rows = report.sets[0]!.rows
  const r6 = rows.find((row) => row.rallyId === 'r6')!
  const r7 = rows.find((row) => row.rallyId === 'r7')!
  const r8 = rows.find((row) => row.rallyId === 'r8')!
  const r9 = rows.find((row) => row.rallyId === 'r9')!
  expect(r6.server).toBe('home')
  expect(r6.homeRotation).toBe(1)
  expect(r6.awayRotation).toBe(1)
  expect(r7.homeScore).toBe(5)
  expect(r7.awayScore).toBe(1)
  expect(r7.server).toBe('away')
  expect(r7.awayRotation).toBe(2)
  expect(r7.homeRotation).toBe(1)
  expect(r8.homeScore).toBe(r9.homeScore)
  expect(r8.awayScore).toBe(r9.awayScore)
  expect(r8.homeRotation).toBe(r9.homeRotation)
  expect(r8.awayRotation).toBe(r9.awayRotation)
  expect(r8.server).toBe(r9.server)
  expect(r9.homeRotation).toBe(2)

  const homeRot1 = await getMatchReport(request, { setId: project.sets[0]!.id, rotationTeam: 'home', rotation: 1 })
  expect(teamStat(homeRot1.stats!, 'home').rallyIds).toContain('r7')
  expect(teamStat(homeRot1.stats!, 'away').rallyIds).toContain('r6')
  const homeRot2 = await getMatchReport(request, { setId: project.sets[0]!.id, rotationTeam: 'home', rotation: 2 })
  expect(teamStat(homeRot2.stats!, 'home').rallyIds).not.toContain('r7')
  expect(teamStat(homeRot2.stats!, 'home').rallyIds).not.toContain('r8')
  expect(teamStat(homeRot2.stats!, 'home').rallyIds).toEqual(expect.arrayContaining(['r9', 'r10']))

  await openReport(page)
  const walk = walkTable(page)
  await expect(walk.locator('tbody tr').nth(5).locator('td').nth(3)).toHaveText('1')
  await expect(walk.locator('tbody tr').nth(6).locator('td').nth(3)).toHaveText('1')
  await expect(walk.locator('tbody tr').nth(6).locator('td').nth(4)).toHaveText('2')
  await expect(walk.locator('tbody tr').nth(7).locator('td').nth(3)).toHaveText('2')
  await expect(walk.locator('tbody tr').nth(8).locator('td').nth(3)).toHaveText('2')

  await selectRally(page, 6)
  await expect(page.locator('.sidebar .hint').first()).toContainText(`${project.home.name} rotation 1`)
  await selectRally(page, 7)
  await expect(page.locator('.sidebar .hint').first()).toContainText(`${project.home.name} rotation 2`)
  await selectRally(page, 8)
  await expect(page.locator('.sidebar .hint').first()).toContainText(`${project.home.name} rotation 2`)
})

test('twelve all receive in rotation four stays on rotation four', async ({ page, request }) => {
  const book = controlledScorebook(sample)
  await loadProject(request, book)
  await openApp(page)
  await expect(page.getByText('Controlled two set scorebook')).toBeVisible()

  const report = await getMatchReport(request, { setId: 'sb-set-1' })
  const atTwelve = report.sets[0]!.rows.find((row) => row.rallyId === 'sb-a-r25')!
  const afterSideOut = report.sets[0]!.rows.find((row) => row.rallyId === 'sb-a-r26')!
  const afterReplay = report.sets[0]!.rows.find((row) => row.rallyId === 'sb-a-r27')!
  expect(atTwelve.homeScore).toBe(12)
  expect(atTwelve.awayScore).toBe(12)
  expect(atTwelve.server).toBe('away')
  expect(atTwelve.homeRotation).toBe(4)
  expect(afterSideOut.homeScore).toBe(13)
  expect(afterSideOut.awayScore).toBe(12)
  expect(afterSideOut.homeRotation).toBe(5)
  expect(afterReplay.homeScore).toBe(13)
  expect(afterReplay.awayScore).toBe(12)
  expect(afterReplay.homeRotation).toBe(5)
  expect(report.sets[0]!.homeScore).toBe(14)
  expect(report.sets[0]!.awayScore).toBe(12)

  const rot4 = await getMatchReport(request, { setId: 'sb-set-1', rotationTeam: 'home', rotation: 4 })
  expect(teamStat(rot4.stats!, 'home').rallyIds).toContain('sb-a-r25')
  expect(teamStat(rot4.stats!, 'home').rallyIds).not.toContain('sb-a-r26')
  const rot5 = await getMatchReport(request, { setId: 'sb-set-1', rotationTeam: 'home', rotation: 5 })
  expect(teamStat(rot5.stats!, 'home').rallyIds).toContain('sb-a-r27')
  expect(teamStat(rot5.stats!, 'home').rallyIds).not.toContain('sb-a-r25')

  await openReport(page)
  await expect(page.locator('.scoreboard strong').nth(0)).toHaveText('14')
  await expect(page.locator('.scoreboard strong').nth(1)).toHaveText('12')
  await selectRally(page, 24)
  await expect(page.locator('.sidebar .hint').first()).toContainText('Harbor Club rotation 4')
  await expect(page.locator('.scoreboard strong').nth(0)).toHaveText('14')
  await selectRally(page, 25)
  await expect(page.locator('.sidebar .hint').first()).toContainText('Harbor Club rotation 5')
  await selectRally(page, 26)
  await expect(page.locator('.sidebar .hint').first()).toContainText('Harbor Club rotation 5')
})

test('verified six skill stats count stored outcomes and update after review', async ({ page, request }) => {
  const project = await getProject(request)
  await selectRally(page, 2)
  const add = field(page, 'Add contact').locator('select')
  for (const skill of ['serve', 'reception', 'set', 'attack', 'block', 'dig']) {
    await expect(add.locator(`option[value="${skill}"]`)).toHaveCount(1)
  }
  await expect(page.locator('.event-list button').filter({ hasText: '· serve ·' }).first()).toBeVisible()
  await expect(page.locator('.event-list button').filter({ hasText: '· reception ·' }).first()).toBeVisible()
  await expect(page.locator('.event-list button').filter({ hasText: '· set ·' }).first()).toBeVisible()
  await expect(page.locator('.event-list button').filter({ hasText: '· attack ·' }).first()).toBeVisible()
  await expect(page.locator('.event-list button').filter({ hasText: '· dig ·' }).first()).toBeVisible()
  await selectRally(page, 1)
  await expect(page.locator('.event-list button').filter({ hasText: '· block ·' }).first()).toBeVisible()
  await selectRally(page, 2)

  await openReport(page)
  const players = playerTable(page)
  await expect(players.getByRole('columnheader', { name: 'Attacks' })).toBeVisible()
  await expect(players.getByRole('columnheader', { name: 'Aces' })).toBeVisible()
  await expect(players.getByRole('columnheader', { name: 'Pass +' })).toBeVisible()
  await expect(players.getByRole('columnheader', { name: 'Assists' })).toBeVisible()
  await expect(players.getByRole('columnheader', { name: 'Digs' })).toBeVisible()
  await expect(players.getByRole('columnheader', { name: 'Blocks' })).toBeVisible()

  const maya = players.locator('tbody tr').filter({ hasText: 'Maya Chen' })
  await expect(maya.locator('td').nth(4)).toHaveText('1')
  const riley = players.locator('tbody tr').filter({ hasText: 'Riley Okonkwo' })
  await expect(riley.locator('td').nth(1)).toHaveText('2')
  await expect(riley.locator('td').nth(2)).toHaveText('2')
  const quinn = players.locator('tbody tr').filter({ hasText: 'Quinn Adler' })
  await expect(quinn.locator('td').nth(6)).toHaveText('1.000')
  await expect(quinn.locator('td').nth(8)).toHaveText('1')
  const samir = players.locator('tbody tr').filter({ hasText: 'Samir Patel' })
  await expect(samir.locator('td').nth(7)).toHaveText('0')

  const before = await getMatchReport(request, { setId: project.sets[0]!.id })
  expect(playerStat(before.stats!, 'home', 'h1').serveAces).toBe(1)
  expect(playerStat(before.stats!, 'home', 'h3').setAssists).toBe(0)
  expect(playerStat(before.stats!, 'home', 'h4').blockShares).toBe(0)
  expect(teamStat(before.stats!, 'home').digs).toBe(2)
  expect(teamStat(before.stats!, 'away').receptionAttempts).toBe(6)

  await selectRally(page, 2)
  await page.getByRole('button', { name: /16.50s · set/ }).click()
  await page.getByLabel('Assist credit').check()
  await waitForSaved(page)

  await selectRally(page, 1)
  await page.getByRole('button', { name: /10.80s · block/ }).click()
  await field(page, 'Block credit').locator('select').selectOption('solo')
  await waitForSaved(page)

  await openReport(page)
  await expect(playerTable(page).locator('tbody tr').filter({ hasText: 'Samir Patel' }).locator('td').nth(7)).toHaveText('1')
  await expect(playerTable(page).locator('tbody tr').filter({ hasText: 'Jordan Hale' }).locator('td').nth(9)).toHaveText('1.000')

  const after = await getMatchReport(request, { setId: project.sets[0]!.id })
  expect(playerStat(after.stats!, 'home', 'h3').setAssists).toBe(1)
  expect(playerStat(after.stats!, 'home', 'h4').blockSolos).toBe(1)
  expect(teamStat(after.stats!, 'home').setAssists).toBe(1)
  expect(teamStat(after.stats!, 'home').blockSolos).toBe(1)
})

test('rotation table sorts one to six by rotation and by scored points', async ({ page }) => {
  await openReport(page)
  expect(await rotationOrder(page)).toEqual([1, 2, 3, 4, 5, 6])
  await expect(rotationTable(page).locator('tbody tr').nth(0).locator('td').nth(4)).toHaveText('6')
  await expect(rotationTable(page).locator('tbody tr').nth(1).locator('td').nth(4)).toHaveText('1')
  await expect(rotationTable(page).locator('tbody tr').nth(2).locator('td').nth(4)).toHaveText('0')

  await rotationTable(page).getByRole('button', { name: 'Rotation', exact: true }).click()
  expect(await rotationOrder(page)).toEqual([6, 5, 4, 3, 2, 1])

  await rotationTable(page).getByRole('button', { name: 'Scored', exact: true }).click()
  const scoredOrder = await rotationOrder(page)
  expect(scoredOrder[0]).toBe(1)
  expect(scoredOrder[1]).toBe(2)
  await expect(rotationTable(page).locator('tbody tr').nth(0).locator('td').nth(4)).toHaveText('6')
  await expect(rotationTable(page).locator('tbody tr').nth(1).locator('td').nth(4)).toHaveText('1')

  await rotationTable(page).getByRole('button', { name: 'Side out', exact: true }).click()
  const sideOutOrder = await rotationOrder(page)
  expect(sideOutOrder[0]).toBe(1)
})

test('rotation filters use either team and apply to both teams including opponent attacks', async ({ page, request }) => {
  const project = await getProject(request)
  await openReport(page)
  await expect(page.getByLabel('Reference team')).toHaveValue('home')
  await page.getByLabel('Rotation filter').selectOption('1')
  await expect(page.getByText(/Watch contributing rally/)).toHaveCount(
    (teamStat((await getMatchReport(request, { setId: 'set-1', rotationTeam: 'home', rotation: 1 })).stats!, 'home')
      .rallyIds as string[]).length,
  )

  const homeRot1 = await getMatchReport(request, { setId: 'set-1', rotationTeam: 'home', rotation: 1 })
  expect(teamStat(homeRot1.stats!, 'away').attackAttempts).toBe(3)
  expect(teamStat(homeRot1.stats!, 'away').attackRallyIds).toEqual(['r1', 'r2', 'r3'])
  expect(playerStat(homeRot1.stats!, 'away', 'a3').attackAttempts).toBe(1)
  const unfiltered = await getMatchReport(request, { setId: 'set-1' })
  expect(playerStat(unfiltered.stats!, 'away', 'a3').attackAttempts).toBe(2)
  expect(homeRot1.stats!.rotationRows).toHaveLength(6)
  expect(homeRot1.stats!.rotationRows!.map((row) => row.rotation)).toEqual([1, 2, 3, 4, 5, 6])

  const noah = playerTable(page).locator('tbody tr').filter({ hasText: 'Noah Berg' })
  await expect(noah.locator('td').nth(1)).toHaveText('1')

  await page.getByLabel('Reference team').selectOption('away')
  await page.getByLabel('Rotation filter').selectOption('2')
  await expect(page.getByLabel('Reference team')).toHaveValue('away')
  const awayRot2 = await getMatchReport(request, { setId: 'set-1', rotationTeam: 'away', rotation: 2 })
  expect(teamStat(awayRot2.stats!, 'home').rallyIds).toEqual(['r7', 'r9', 'r10'])
  expect(teamStat(awayRot2.stats!, 'away').rallyIds).toEqual(['r7', 'r9', 'r10'])
  await expect(page.getByRole('button', { name: 'Watch contributing rally r7', exact: true })).toBeVisible()
  await expect(page.getByRole('button', { name: 'Watch contributing rally r1', exact: true })).toHaveCount(0)
  await expect(page.getByRole('button', { name: 'Watch contributing rally r10', exact: true })).toBeVisible()

  await rotationTable(page).getByRole('button', { name: '2', exact: true }).click()
  await expect(page.getByLabel('Rotation filter')).toHaveValue('2')
  expect(project.sets[0]!.id).toBe('set-1')
})

test('set totals and whole match totals stay distinct', async ({ page, request }) => {
  await openReport(page)
  await expect(page.getByRole('button', { name: 'This set', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.getByText(/Totals cover this set/)).toBeVisible()
  const setHome = Number(await playerTable(page).locator('tbody tr').filter({ hasText: 'Riley Okonkwo' }).locator('td').nth(2).innerText())
  expect(setHome).toBe(2)

  await page.getByRole('button', { name: 'Whole match', exact: true }).click()
  await expect(page.getByText(/Totals cover the whole match/)).toBeVisible()
  await expect(page.getByText(/Some sets are still partial/)).toBeVisible()

  await openView(page, 'Review')
  await page.getByRole('button', { name: /Set 2/ }).click()
  await openReport(page)
  await page.getByRole('button', { name: 'This set', exact: true }).click()
  await expect(page.getByText(/Totals cover this set/)).toBeVisible()
  await expect(playerTable(page).locator('tbody tr').filter({ hasText: 'Riley Okonkwo' }).locator('td').nth(2)).toHaveText('0')
  await expect(rotationTable(page).locator('tbody tr').nth(0).locator('td').nth(4)).toHaveText('0')

  await page.getByRole('button', { name: 'Whole match', exact: true }).click()
  await expect(playerTable(page).locator('tbody tr').filter({ hasText: 'Riley Okonkwo' }).locator('td').nth(2)).toHaveText('2')
  const match = await getMatchReport(request)
  const set2 = await getMatchReport(request, { setId: 'set-2' })
  expect(teamStat(match.stats!, 'home').pointsScored).toBe(7)
  expect(teamStat(set2.stats!, 'home').pointsScored).toBe(0)
})

test('contributing rally buttons open film and seek to the play', async ({ page, request }) => {
  const project = await getProject(request)
  const rally = project.sets[0]!.rallies.find((item) => item.id === 'r9')!
  await openReport(page)
  await page.getByLabel('Rotation filter').selectOption('2')
  await page.getByRole('button', { name: 'Watch contributing rally r9', exact: true }).click()
  await expect(page.getByRole('button', { name: 'Review' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('.inspector')).toContainText(`${rally.start.toFixed(2)}s`)
  await waitForVideo(page)
  await expect.poll(async () => Math.abs((await videoState(page)).currentTime - rally.start)).toBeLessThan(0.25)

  await openReport(page)
  await page.getByLabel('Rotation filter').selectOption('')
  const rileyFilm = playerTable(page).locator('tbody tr').filter({ hasText: 'Riley Okonkwo' }).getByRole('button')
  await rileyFilm.click()
  await expect(page.getByRole('button', { name: 'Review' })).toHaveAttribute('aria-pressed', 'true')
  await waitForVideo(page)
  const opened = (await videoState(page)).currentTime
  const starts = project.sets[0]!.rallies.map((item) => item.start)
  expect(starts.some((start) => Math.abs(opened - start) < 0.25)).toBeTruthy()

  await openReport(page)
  await rotationTable(page).locator('tbody tr').nth(1).getByRole('button', { name: /rallies/ }).click()
  await expect(page.getByRole('button', { name: 'Review' })).toHaveAttribute('aria-pressed', 'true')
  await waitForVideo(page)
  await expect.poll(async () => Math.abs((await videoState(page)).currentTime - rally.start)).toBeLessThan(0.25)
})

test('score correction, side change and checkpoint rewrite later rows', async ({ page, request }) => {
  const project = await getProject(request)
  await selectRally(page, 1)
  await page.getByRole('button', { name: 'Switch sides' }).click()
  await waitForSaved(page)
  await expect(page.locator('.sidebar .hint').first()).toContainText(`${project.away.name} near`)
  await expect(page.getByText(/switch · side change/)).toBeVisible()

  await selectRally(page, 5)
  await page.getByRole('button', { name: `${project.home.name} won` }).click()
  await page.getByRole('button', { name: 'Confirm point', exact: true }).click()
  await waitForSaved(page)

  const corrected = await getMatchReport(request, { setId: 'set-1' })
  const r7 = corrected.sets[0]!.rows.find((row) => row.rallyId === 'r7')!
  const r10 = corrected.sets[0]!.rows.find((row) => row.rallyId === 'r10')!
  expect(r7.homeScore).toBe(6)
  expect(r7.awayScore).toBe(0)
  expect(r7.server).toBe('home')
  expect(r7.homeRotation).toBe(1)
  expect(r7.awayRotation).toBe(1)
  expect(corrected.sets[0]!.homeScore).toBe(8)
  expect(corrected.sets[0]!.awayScore).toBe(1)
  expect(r10.homeRotation).toBe(1)

  await openReport(page)
  await expect(page.locator('.scoreboard strong').nth(0)).toHaveText('8')
  await expect(page.locator('.scoreboard strong').nth(1)).toHaveText('1')

  await selectRally(page, 9)
  await page.getByRole('button', { name: 'Add checkpoint' }).click()
  await waitForSaved(page)
  const matched = await getMatchReport(request, { setId: 'set-1' })
  expect(matched.sets[0]!.conflicts).toEqual([])

  const live = await getProject(request)
  const broken = structuredClone(live)
  const checkpoint = broken.sets[0]!.changes!.find((change) => change.kind === 'checkpoint')!
  checkpoint.homeScore = 1
  checkpoint.awayScore = 0
  await loadProject(request, broken)
  await openApp(page)
  const conflicted = await getMatchReport(request, { setId: 'set-1' })
  expect(conflicted.sets[0]!.conflicts.some((item) => /Checkpoint before rally r10/.test(item))).toBeTruthy()
  await openView(page, 'Review')
  await expect(page.getByRole('status')).toContainText(/Checkpoint before rally r10/)
  await openReport(page)
  await expect(page.locator('.report-panel')).toContainText(/Checkpoint before rally r10/)

  await selectRally(page, 3)
  await page.getByRole('button', { name: `${project.home.name} +1` }).click()
  await waitForSaved(page)
  const adjusted = await getMatchReport(request, { setId: 'set-1' })
  const r4 = adjusted.sets[0]!.rows.find((row) => row.rallyId === 'r4')!
  expect(r4.homeScore).toBe(4)
  expect(r4.homeRotation).toBe(1)
})

test('history restore writes a new revision and keeps earlier snapshots', async ({ page, request }) => {
  const before = await getProject(request)
  const historyBefore = await getHistory(request)
  expect(historyBefore.revisions.length).toBeGreaterThan(0)

  await openView(page, 'Team')
  await page.getByLabel('Match name').fill('Stage 2 restore check')
  await waitForSaved(page)
  const renamed = await getProject(request)
  expect(renamed.name).toBe('Stage 2 restore check')
  expect(renamed.revision).toBeGreaterThan(before.revision)

  await openView(page, 'Backup')
  await expect(page.getByRole('heading', { name: 'Edit history' })).toBeVisible()
  await page.getByRole('button', { name: new RegExp(`Revision ${before.revision} ·`) }).click()
  await expect(page.locator('footer.statusbar')).toContainText(`Inspecting revision ${before.revision}`)
  await page.locator('.event-list .row').filter({ hasText: `Revision ${before.revision} ·` }).getByRole('button', { name: 'Restore' }).click()
  await expect(page.getByText(new RegExp(`Restored revision ${before.revision} as a new save`))).toBeVisible()
  await waitForSaved(page)

  const restored = await getProject(request)
  expect(restored.name).toBe(before.name)
  expect(restored.revision).toBeGreaterThan(renamed.revision)
  const historyAfter = await getHistory(request)
  expect(historyAfter.revisions.some((item) => item.revision === before.revision)).toBeTruthy()
  expect(historyAfter.revisions.some((item) => item.revision === renamed.revision)).toBeTruthy()
  expect(historyAfter.revisions[0]!.revision).toBe(restored.revision)
  await expect(page.locator('header.topbar')).toContainText(before.name)
})

test('full match scorebook reconciles set scores and six skill totals', async ({ page, request }) => {
  const fixture = readJson(writeFullMatchJson()) as Project
  const live = await getProject(request)
  fixture.revision = live.revision
  for (const set of fixture.sets) {
    set.videoId = live.sets[0]!.videoId
    set.duration = Math.max(set.duration, live.sets[0]!.duration)
  }
  await loadProject(request, fixture)
  await openApp(page)
  await expect(page.getByText('Northline vs Redcedar full match')).toBeVisible()

  const expectedScores = [
    { id: 'fm-set-1', homeScore: 25, awayScore: 21 },
    { id: 'fm-set-2', homeScore: 22, awayScore: 25 },
    { id: 'fm-set-3', homeScore: 15, awayScore: 13 },
  ]
  const match = await getMatchReport(request)
  expect(match.sets.map((item) => ({ id: item.id, homeScore: item.homeScore, awayScore: item.awayScore }))).toEqual(expectedScores)
  expect(match.sets.every((item) => item.conflicts.length === 0 && item.complete)).toBeTruthy()
  expect(match.stats!.partial).toBeFalsy()

  const sheet = independentSkillCounts(fixture)
  for (const side of ['home', 'away'] as const) {
    const team = teamStat(match.stats!, side)
    expect(team.pointsScored).toBe(sheet[side].points)
    expect(team.attackAttempts).toBe(sheet[side].attacks)
    expect(team.attackKills).toBe(sheet[side].kills)
    expect(team.attackErrors).toBe(sheet[side].attackErrors)
    expect(team.serveAttempts).toBe(sheet[side].serves)
    expect(team.serveAces).toBe(sheet[side].aces)
    expect(team.serveErrors).toBe(sheet[side].serveErrors)
    expect(team.receptionAttempts).toBe(sheet[side].receptions)
    expect(team.setAttempts).toBe(sheet[side].sets)
    expect(team.setAssists).toBe(sheet[side].assists)
    expect(team.digs).toBe(sheet[side].digs)
    expect(team.blockSolos).toBe(sheet[side].solos)
    expect(team.blockAssists).toBe(sheet[side].blockAssists)
  }
  expect(sheet.home.points).toBe(62)
  expect(sheet.away.points).toBe(59)
  expect(sheet.home.assists).toBeGreaterThan(0)
  expect(sheet.home.digs).toBeGreaterThan(0)
  expect(sheet.home.solos + sheet.home.blockAssists).toBeGreaterThan(0)
  expect(sheet.away.receptions).toBeGreaterThan(0)
  expect(sheet.home.aces + sheet.away.aces).toBeGreaterThan(0)

  const summed = { home: 0, away: 0, awayAttacks: 0 }
  for (const row of match.stats!.rotationRows!) {
    summed.home += Number(teamStat({ ...match.stats!, teams: row.teams }, 'home').pointsScored)
    summed.away += Number(teamStat({ ...match.stats!, teams: row.teams }, 'away').pointsScored)
    summed.awayAttacks += Number(teamStat({ ...match.stats!, teams: row.teams }, 'away').attackAttempts)
  }
  expect(summed.home).toBe(62)
  expect(summed.away).toBe(59)
  expect(summed.awayAttacks).toBe(sheet.away.attacks)

  const rot4 = await getMatchReport(request, { rotationTeam: 'home', rotation: 4 })
  const bucket = match.stats!.rotationRows!.find((row) => row.rotation === 4)!
  expect(teamStat(rot4.stats!, 'away').attackAttempts).toBe(teamStat({ ...match.stats!, teams: bucket.teams }, 'away').attackAttempts)
  expect(teamStat(rot4.stats!, 'away').attackAttempts).toBeGreaterThan(0)
  expect((teamStat(rot4.stats!, 'away').attackRallyIds as string[]).every((id) => id.startsWith('fm-set-'))).toBeTruthy()

  const set1 = await getMatchReport(request, { setId: 'fm-set-1' })
  expect(teamStat(set1.stats!, 'home').pointsScored).toBe(25)
  expect(teamStat(set1.stats!, 'away').pointsScored).toBe(21)
  expect(teamStat(match.stats!, 'home').pointsScored).toBe(62)

  await openReport(page)
  await expect(page.locator('.scoreboard strong').nth(0)).toHaveText('25')
  await expect(page.locator('.scoreboard strong').nth(1)).toHaveText('21')
  await expect(page.getByText(/Totals cover this set/)).toBeVisible()
  await page.getByRole('button', { name: 'Whole match', exact: true }).click()
  await expect(page.getByText(/Totals cover the whole match/)).toBeVisible()
  await expect(page.getByText(/Some sets are still partial/)).toHaveCount(0)
  await expect(playerTable(page).locator('tbody tr').first()).toBeVisible()
  const nora = playerTable(page).locator('tbody tr').filter({ hasText: 'Nora Ellis' })
  await expect(nora).toBeVisible()

  await openView(page, 'Review')
  await page.getByRole('button', { name: /Set 3/ }).click()
  await openReport(page)
  await expect(page.locator('.scoreboard strong').nth(0)).toHaveText('15')
  await expect(page.locator('.scoreboard strong').nth(1)).toHaveText('13')
  await page.getByRole('button', { name: 'This set', exact: true }).click()
  const set3Sheet = independentSkillCounts(fixture, 'fm-set-3')
  expect(teamStat((await getMatchReport(request, { setId: 'fm-set-3' })).stats!, 'home').pointsScored).toBe(set3Sheet.home.points)

  await openView(page, 'Review')
  await page.getByRole('button', { name: /Set 3/ }).click()
  await page.locator('.rally-list button').nth(8).click()
  await expect(page.locator('.sidebar .hint').first()).toContainText(/near/)
  const set3 = match.sets.find((item) => item.id === 'fm-set-3')!
  const beforeSwitch = set3.rows.find((row) => row.rallyId === 'fm-set-3-r8')
  const afterSwitch = set3.rows.find((row) => row.rallyId === 'fm-set-3-r9')
  expect(beforeSwitch?.near).not.toBe(afterSwitch?.near)
  expect(afterSwitch?.homeScore).toBe(5)
  expect(afterSwitch?.awayScore).toBe(3)
})
