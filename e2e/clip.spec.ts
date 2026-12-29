import { expect, test, type Page } from '@playwright/test'
import { getProject, openApp, openView, videoState, type Project } from './helpers.ts'

let project: Project

test.beforeEach(async ({ request, page }) => {
  project = await getProject(request)
  await openApp(page)
  await openView(page, 'Court')
})

async function open(page: Page, name: 'contact' | 'rally') {
  const rally = project.sets[0]!.rallies[2]!
  const contact = rally.contacts[2]!
  await page.getByLabel('Path skill').selectOption('rally')
  await page.getByLabel('Court rally').selectOption({ label: 'Set 1 rally 3' })
  const row = page.getByRole('list', { name: 'Court events' }).getByRole('listitem').nth(2)
  await row.getByRole('button', { name: name === 'contact' ? /^Open contact at/ : /Open rally at/ }).click()
  await expect(page.locator('video')).toBeVisible()
  return { rally, contact }
}

async function pausedAt(page: Page): Promise<number> {
  await expect.poll(async () => (await videoState(page)).paused === false, { timeout: 10_000 }).toBe(true)
  await expect.poll(async () => (await videoState(page)).paused, { timeout: 15_000 }).toBe(true)
  return (await videoState(page)).currentTime
}

test('open contact plays from one second before to two seconds after, then pauses', async ({ page }) => {
  const { contact } = await open(page, 'contact')
  await expect.poll(async () => (await videoState(page)).currentTime).toBeGreaterThanOrEqual(contact.time - 1.05)
  expect((await videoState(page)).currentTime).toBeLessThan(contact.time + 1)
  await expect(page.getByRole('group', { name: 'Match film' })).toBeFocused()
  const stopped = await pausedAt(page)
  expect(stopped).toBeGreaterThanOrEqual(contact.time + 1.95)
  expect(stopped).toBeLessThan(contact.time + 2.3)
  await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeVisible()
})

test('open rally plays the whole rally and pauses at its end', async ({ page }) => {
  const { rally } = await open(page, 'rally')
  expect((await videoState(page)).currentTime).toBeLessThan(rally.start + 1)
  const stopped = await pausedAt(page)
  expect(stopped).toBeGreaterThanOrEqual(rally.end - 0.05)
  expect(stopped).toBeLessThan(rally.end + 0.3)
})

test('a manual pause and play cancels the automatic pause', async ({ page }) => {
  const { contact } = await open(page, 'contact')
  await page.getByRole('button', { name: 'Pause' }).click()
  await page.getByRole('button', { name: 'Play', exact: true }).click()
  await expect.poll(async () => (await videoState(page)).currentTime, { timeout: 15_000 }).toBeGreaterThan(contact.time + 2.8)
  expect((await videoState(page)).paused).toBe(false)
})

test('a browser that blocks playback shows the film paused at the start of the clip', async ({ page }) => {
  await page.evaluate(() => {
    HTMLMediaElement.prototype.play = () => Promise.reject(new DOMException('blocked', 'NotAllowedError'))
  })
  const { contact } = await open(page, 'contact')
  await expect(page.locator('footer.statusbar')).toContainText('blocked playback')
  await expect(page.getByRole('button', { name: 'Play', exact: true })).toBeVisible()
  await expect.poll(async () => (await videoState(page)).currentTime).toBeCloseTo(contact.time - 1, 1)
})
