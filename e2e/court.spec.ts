import { expect, test } from '@playwright/test'
import { getProject, openApp, openView, resetSample, waitForSaved, type Project } from './helpers.ts'

let sample: Project

test.beforeAll(async ({ request }) => {
  sample = structuredClone(await getProject(request))
})

test.beforeEach(async ({ request, page }) => {
  await page.waitForTimeout(400)
  await resetSample(request, sample)
  await openApp(page)
  await openView(page, 'Court')
})

test('a drawn or typed area counts kills and keeps its numbers across views', async ({ page }) => {
  const result = page.getByTestId('court-area-result')
  await page.getByLabel('Area across from (m)').fill('-2')
  await page.getByLabel('Area across to (m)').fill('11')
  await page.getByLabel('Area along from (m)').fill('-3')
  await page.getByLabel('Area along to (m)').fill('21')
  await expect(result).toContainText(/\d+ kills? on \d+ mapped attacks? ending here, \d+% of mapped attacks, \d+ other attacks? unmapped\./)
  const wholeCourt = await result.locator('p').first().innerText()

  await page.getByRole('button', { name: 'Camera view' }).click()
  await expect(result.locator('p').first()).toHaveText(wholeCourt)
  await page.getByRole('button', { name: 'Team view' }).click()

  await page.getByRole('button', { name: 'Clear area' }).click()
  await page.getByRole('button', { name: 'Draw area' }).click()
  const court = page.getByRole('group', { name: 'Volleyball court with editable paths' })
  await court.scrollIntoViewIfNeeded()
  const box = (await court.boundingBox())!
  await page.mouse.move(box.x + box.width * 0.5, box.y + box.height * 0.15)
  await page.mouse.down()
  await page.mouse.move(box.x + box.width * 0.9, box.y + box.height * 0.85, { steps: 4 })
  await page.mouse.up()
  await expect(court.locator('[data-area]')).toHaveCount(1)
  expect(Number(await page.getByLabel('Area along from (m)').inputValue())).toBeCloseTo(9, 0)
  await expect(result).toContainText('mapped attack')
})

test('full rally mode numbers contacts and highlights the one at the film time', async ({ page }) => {
  await page.getByLabel('Path skill').selectOption('rally')
  await page.getByLabel('Court rally').selectOption({ label: 'Set 1 rally 3' })
  const rally = sample.sets[0]!.rallies[2]!
  const events = page.getByRole('list', { name: 'Court events' }).getByRole('listitem')
  await expect(events).toHaveCount(rally.contacts.length)
  await expect(events.nth(0)).toContainText('1. Open rally at')

  const third = rally.contacts[2]!
  await page.getByLabel('Film time').fill(third.time.toFixed(2))
  const court = page.getByRole('group', { name: 'Volleyball court with editable paths' })
  await expect(court.locator('[data-current="true"]')).toHaveAttribute('data-contact', third.id)
  await expect(events.nth(2)).toHaveAttribute('aria-current', 'true')

  const open = events.nth(2).getByRole('button', { name: /Open contact at/ })
  await open.focus()
  await page.keyboard.press('Enter')
  await expect(page.getByRole('button', { name: 'Review' })).toHaveAttribute('aria-pressed', 'true')
  await expect(page.locator('.inspector')).toContainText(`${third.time.toFixed(2)}s · ${third.skill}`)
})

test('placing a point from Review says what a court click does and shows the court', async ({ page }) => {
  await openView(page, 'Review')
  await page.locator('.rally-list button').nth(2).click()
  await page.getByRole('button', { name: 'Place end' }).click()
  await expect(page.getByRole('status').filter({ hasText: 'Click the court to place the end of the' })).toBeVisible()
  await expect(page.getByRole('group', { name: 'Volleyball court with editable paths' })).toBeFocused()
  await expect(page.getByRole('group', { name: 'Volleyball court with editable paths' })).toBeInViewport()
})

test('an estimated point is drawn dashed and a saved court filter comes back', async ({ page, request }) => {
  const rally = sample.sets[0]!.rallies.find((item) => item.contacts.some((contact) => contact.skill === 'attack' && contact.origin))!
  const attack = rally.contacts.find((contact) => contact.skill === 'attack' && contact.origin)!
  await openView(page, 'Review')
  await page.locator('.rally-list button').nth(sample.sets[0]!.rallies.indexOf(rally)).click()
  await page.getByRole('button', { name: new RegExp(`${attack.time.toFixed(2)}s · attack`) }).click()
  await page.getByLabel('Origin is an estimate').check()
  await waitForSaved(page)

  await openView(page, 'Court')
  const path = page.locator(`[data-contact="${attack.id}"]`)
  await expect(path.locator('[data-estimate]')).toHaveText('estimate')
  await expect(path.locator('[data-segment]').first()).toHaveAttribute('stroke-dasharray', '7 5')

  await page.getByLabel('Kill kind').selectOption('floor')
  await page.getByLabel('Filter name').fill('Clean kills')
  await page.getByRole('button', { name: 'Save court filter' }).click()
  await waitForSaved(page)
  const saved = (await getProject(request)).filters.find((item) => item.name === 'Clean kills')
  expect(saved?.criteria).toMatchObject({ skill: 'attack', killKind: 'floor' })

  await page.getByRole('button', { name: 'Clear filters' }).click()
  await expect(page.getByLabel('Kill kind')).toHaveValue('')
  await page.getByRole('button', { name: 'Use Clean kills' }).click()
  await expect(page.getByLabel('Kill kind')).toHaveValue('floor')
})
