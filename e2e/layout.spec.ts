import { expect, test, type Page } from '@playwright/test'
import { join } from 'node:path'
import { getProject, openApp, openView, repoRoot } from './helpers.ts'

test.use({ viewport: { width: 390, height: 844 } })

async function expectNoSideScroll(page: Page, view: string) {
  await expect
    .poll(
      () => page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth),
      { message: `${view} scrolls sideways at 390 px` },
    )
    .toBeLessThanOrEqual(0)
}

async function nav(page: Page, name: string) {
  await page.getByRole('navigation', { name: 'Main views' }).getByRole('button', { name }).click()
}

test('no main view scrolls sideways on a phone', async ({ page, request }) => {
  await openApp(page)
  await page.locator('.rally-list button').nth(2).click()
  await page.locator('.inspector .event-list button').nth(1).click()
  await expectNoSideScroll(page, 'Review')

  await openView(page, 'Court')
  await expectNoSideScroll(page, 'Court')
  await page.getByLabel('Path skill').selectOption('rally')
  await expectNoSideScroll(page, 'Court full rally')

  await openView(page, 'Report')
  await expect(page.getByRole('region', { name: 'Export library' })).toBeVisible()
  await expectNoSideScroll(page, 'Report')

  await openView(page, 'Team')
  await expectNoSideScroll(page, 'Team')
  await openView(page, 'Backup')
  await expectNoSideScroll(page, 'Backup')

  await nav(page, 'Tracking')
  await page.getByRole('button', { name: 'Load fictional example' }).click()
  await expectNoSideScroll(page, 'Tracking')

  // Importing does not change the open match, so later specs keep the sample.
  const before = await getProject(request)
  await nav(page, 'Season')
  await page.getByLabel('Project JSON files').setInputFiles(['a', 'b'].map((x) => join(repoRoot(), `fixtures/season/tournament-match-${x}.json`)))
  await page.getByRole('button', { name: 'Import matches' }).click()
  await page.getByText('Team and player measures').click()
  await page.getByLabel('Our team').selectOption({ index: 1 })
  await expect(page.getByRole('table', { name: 'Team measures' })).toBeVisible()
  await page.getByText('Link player records').click()
  await expectNoSideScroll(page, 'Season')
  await page.getByRole('button', { name: 'Show plays for Side-out rate' }).click()
  await expect(page.getByRole('region', { name: 'Contributing plays' })).toBeFocused()
  expect((await getProject(request)).revision).toBe(before.revision)
})

test('Review keeps the film beside the rally controls on a wide screen', async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 960 })
  await openApp(page)
  await page.locator('.rally-list button').nth(9).click()
  await expect(page.locator('video')).toBeInViewport({ ratio: 0.9 })
  await expect(page.getByRole('button', { name: 'Confirm point', exact: true })).toBeInViewport()
  await page.getByRole('button', { name: 'Click origin on video' }).scrollIntoViewIfNeeded()
  await expect(page.locator('video')).toBeInViewport({ ratio: 0.9 })
})
