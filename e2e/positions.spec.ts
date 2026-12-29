import { expect, test } from '@playwright/test'
import { spawnSync } from 'node:child_process'
import { getProject, openApp, putProject, repoRoot } from './helpers.ts'

// Writes the tracks a positions job would save for the first rally. The job needs models and real players.
const SEED = `
from pathlib import Path
import os
from server import positions
from server.store import Store

store = Store(Path(os.environ["BEHIND6_DATA"]), seed_sample=False)
set_obj = store.get_project()["sets"][0]
rally = positions.rallies_of(set_obj)[0]
places = [(7.5, 2.0), (7.5, 7.0), (4.5, 7.0), (1.5, 7.0), (1.5, 2.0), (4.5, 2.0)]
tracks = [
    {"id": index, "votes": {}, "clothes": [], "samples": [
        [round(rally["serve"] - 0.6 + step * 0.2, 3), x, y, 100 * index, 200, 100 * index + 60, 380] for step in range(8)
    ]}
    for index, (x, y) in enumerate(places, 1)
]
positions.save_tracks(store, set_obj["id"], rally["id"], set_obj["videoId"], rally["key"], tracks)
`

test('a player with no number is placed by the rotation, corrected by hand and still there after a reload', async ({ page, request }) => {
  const enabled = { playerTracking: true, jerseyReading: true, skillSuggestions: false }
  expect((await request.patch('/api/tracking/settings', { data: { enabled } })).ok()).toBeTruthy()
  const project = await getProject(request)
  const set = project.sets[0]!
  const slot = (position: number) => set.homeLineup[(set.homeRotation - 1 + position - 1) % 6]!
  const player = project.home.players.find((item) => item.id === slot(3))!
  player.number = ''
  Object.assign(set, {
    calibrations: [{ id: 'cal-e2e', start: 0, corners: [[50, 475], [910, 475], [700, 130], [260, 130]], width: 960, height: 540, version: 1 }],
  })
  await putProject(request, project)
  const seeded = spawnSync(process.env.BEHIND6_E2E_PYTHON || 'python3', ['-c', SEED], { encoding: 'utf8', cwd: repoRoot() })
  expect(seeded.status, seeded.stderr).toBe(0)

  const openPositions = async () => {
    await openApp(page)
    await page.getByRole('navigation', { name: 'Main views' }).getByRole('button', { name: 'Tracking' }).click()
    return page.getByRole('list', { name: 'The six players' })
  }
  let list = await openPositions()
  const row = () => list.getByRole('listitem').filter({ has: page.locator('strong', { hasText: player.name }) })
  await expect(row()).toContainText('Position 3')
  await expect(row()).toContainText('From the rotation and clothes')

  await row().getByRole('combobox').selectOption(player.id)
  await expect(row()).toContainText('Entered by you')

  await page.reload()
  list = await openPositions()
  await expect(row()).toContainText('Entered by you')

  await page.setViewportSize({ width: 390, height: 844 })
  const panel = page.locator('.positions-panel')
  await expect(panel).toBeVisible()
  expect(await panel.evaluate((element) => element.scrollWidth <= element.clientWidth)).toBeTruthy()
  if (process.env.BEHIND6_E2E_SHOT) await panel.screenshot({ path: process.env.BEHIND6_E2E_SHOT })
})
