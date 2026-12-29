import { expect, test, type Page } from '@playwright/test'
import { getProject, openApp, resetSample, waitForSaved, waitForVideo, type Project } from './helpers.ts'

// The sample film's true corners, from _COURT_CORNERS in vision/media.py.
const CORNERS: Array<[number, number]> = [
  [50, 475],
  [910, 475],
  [700, 130],
  [260, 130],
]

let sample: Project

test.beforeAll(async ({ request }) => {
  sample = structuredClone(await getProject(request))
})

test.afterEach(async ({ request, page }) => {
  await resetSample(request, sample)
  await page.waitForTimeout(300)
})

async function clickFilm(page: Page, pixel: [number, number]) {
  const video = page.locator('video')
  await video.scrollIntoViewIfNeeded()
  const position = await video.evaluate((node, [x, y]) => {
    const film = node as HTMLVideoElement
    const rect = film.getBoundingClientRect()
    const scale = Math.min(rect.width / film.videoWidth, rect.height / film.videoHeight)
    return {
      x: rect.left + (rect.width - film.videoWidth * scale) / 2 + x * scale,
      y: rect.top + (rect.height - film.videoHeight * scale) / 2 + y * scale,
    }
  }, pixel)
  await page.mouse.click(position.x, position.y)
}

test('a reviewer calibrates, places a point, edits the corners and recomputes', async ({ page, request }) => {
  await openApp(page)
  await waitForVideo(page)
  const panel = page.getByRole('region', { name: 'Court calibration' })

  await page.locator('.rally-list button').first().click()
  await panel.getByRole('button', { name: 'Mark four corners' }).click()
  for (const corner of CORNERS) await clickFilm(page, corner)
  await expect(panel).toContainText('version 1')
  await expect(page.locator('[data-line="net line"]')).toBeAttached()
  // The lines are drawn in film pixels, so the overlay must cover the video exactly.
  await expect
    .poll(() =>
      page.evaluate(() => {
        const film = document.querySelector('video')!.getBoundingClientRect()
        const lines = document.querySelector('.calibration-overlay')!.getBoundingClientRect()
        return Math.max(...(['x', 'y', 'width', 'height'] as const).map((key) => Math.abs(film[key] - lines[key])))
      }),
    )
    .toBeLessThan(1)
  await page.screenshot({ path: process.env.B6_SHOT ?? test.info().outputPath('overlay.png') })

  await panel.getByRole('button', { name: 'Click origin on video' }).click()
  await clickFilm(page, CORNERS[1]!)
  await waitForSaved(page)
  const origin = async () => (await getProject(request)).sets[0]!.rallies[0]!.contacts[0]!.origin!
  const placed = await origin()
  expect(placed.x).toBeCloseTo(9, 1)
  expect(placed.y).toBeCloseTo(0, 1)

  await panel.getByRole('button', { name: 'Adjust corners' }).click()
  await page.getByRole('button', { name: /Corner near right/ }).focus()
  for (let press = 0; press < 3; press += 1) await page.keyboard.press('Shift+ArrowLeft')
  await panel.getByRole('button', { name: 'Save corners' }).click()
  await expect(panel).toContainText('Needs review (1)')
  await waitForSaved(page)
  expect((await origin()).x).toBe(placed.x)

  await panel.getByRole('button', { name: 'Recompute from the saved pixel' }).click()
  await expect(panel).not.toContainText('Needs review')
  await waitForSaved(page)
  expect((await origin()).x).toBeGreaterThan(9.1)

  await page.reload()
  await waitForVideo(page)
  await expect(page.getByRole('region', { name: 'Court calibration' })).toContainText('version 2')
})

// Real club film at half size. The near end line is behind the camera.
const LINE_CLICKS: Array<[number, number]> = [
  [2, 394.4], [160, 344.35],
  [743.35, 325], [940, 386.27],
  [150, 379.5], [850, 379.5],
  [250, 333.5], [700, 333.5],
]

test('a reviewer calibrates from court lines when the near corners are off screen', async ({ page, request }) => {
  await openApp(page)
  await waitForVideo(page)
  const panel = page.getByRole('region', { name: 'Court calibration' })

  await page.locator('.rally-list button').first().click()
  await panel.getByRole('button', { name: 'Mark court lines' }).click()
  await clickFilm(page, [500, 100])
  await panel.getByRole('button', { name: 'Undo last click' }).click()
  for (const pixel of LINE_CLICKS) await clickFilm(page, pixel)
  await expect(panel).toContainText('version 1')
  await expect(panel).toContainText('You cannot drag corners')
  await expect(page.locator('[data-line="net line"]')).toBeAttached()
  await expect(page.locator('[data-line="near end line"]')).toHaveCount(0)
  await page.screenshot({ path: process.env.B6_LINES_SHOT ?? test.info().outputPath('lines.png') })

  await panel.getByRole('button', { name: 'Click origin on video' }).click()
  await clickFilm(page, [480, 379.5])
  await waitForSaved(page)
  const saved = (await getProject(request)).sets[0]!
  expect(saved.rallies[0]!.contacts[0]!.origin!.y).toBeCloseTo(6, 1)

  await page.reload()
  await waitForVideo(page)
  await expect(page.getByRole('region', { name: 'Court calibration' })).toContainText('version 1')
})
