import { expect, test } from '@playwright/test'
import { getProject, openApp, openView, waitForSaved } from './helpers.ts'

test('a queued reel is marked out of date after a winner correction', async ({ page, request }) => {
  // Two real renders. They take most of this time on a busy computer.
  test.setTimeout(300_000)
  const project = await getProject(request)
  await openApp(page)
  await openView(page, 'Report')
  // Dig rallies are few, so the reel is short.
  await page.locator('.report-panel label.field').filter({ hasText: /^Skill/ }).locator('select').selectOption('dig')
  const library = page.getByRole('region', { name: 'Export library' })
  await library.getByRole('button', { name: 'Queue reel' }).click()
  const reel = library.getByTestId('library-reel')
  await expect(reel).toHaveCount(1, { timeout: 120_000 })
  await expect(reel.getByRole('link', { name: 'Save MP4' })).toBeVisible()
  await expect(reel).not.toContainText('Out of date')

  const listed = await (await request.get('/api/reels')).json()
  const rallyId = listed.reels[0].sourceIds[0].rallyId as string
  const index = project.sets[0]!.rallies.findIndex((rally) => rally.id === rallyId)
  const other = project.sets[0]!.rallies[index]!.winner === 'home' ? project.away.name : project.home.name

  await openView(page, 'Review')
  await page.locator('.rally-list button').nth(index).click()
  await page.getByRole('button', { name: `${other} won` }).click()
  await waitForSaved(page)

  await openView(page, 'Report')
  await expect(reel).toContainText('Out of date')
  await reel.getByRole('button', { name: 'Rebuild' }).click()
  await expect(library.getByTestId('library-reel')).toHaveCount(2, { timeout: 120_000 })
  await expect(library.getByTestId('library-reel').filter({ hasText: 'Out of date' })).toHaveCount(1)
})
