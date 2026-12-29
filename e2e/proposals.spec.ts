import { expect, test } from '@playwright/test'
import { getProject, openApp } from './helpers.ts'

test('a reviewer saves a suggestion, loops it, accepts it and undoes it', async ({ page, request }) => {
  const enabled = { playerTracking: true, jerseyReading: true, skillSuggestions: true }
  expect((await request.patch('/api/tracking/settings', { data: { enabled } })).ok()).toBeTruthy()
  const before = await getProject(request)
  const set = before.sets[0]!
  const player = before.home.players.find((item) => item.id === set.homeLineup[0])!
  const time = set.rallies[0]!.start + 1
  const fixture = {
    lineup: [{ id: player.id, jersey: player.number }],
    players: [player],
    frames: [time, time + 0.1].map((at) => ({ time: at, detections: [{ box: [90, 90, 110, 110], jersey: player.number, jerseyConfidence: 0.9 }] })),
    events: [{ id: 'e1', time, ball: [100, 110], cue: 'ball_contact', candidateSkill: 'attack' }],
    labels: [],
  }

  await openApp(page)
  await page.getByRole('navigation', { name: 'Main views' }).getByRole('button', { name: 'Tracking' }).click()
  await page.getByText('Observation JSON input').click()
  await page.getByLabel('Observation data').fill(JSON.stringify(fixture))
  await page.getByRole('button', { name: 'Evaluate observations' }).click()
  await page.getByRole('button', { name: 'Save suggestions for review' }).click()

  const card = page.getByRole('article', { name: /Suggested attack/ })
  await expect(card).toContainText('Accepting returns it to unconfirmed')
  expect(await getProject(request)).toEqual(before)

  await card.getByRole('button', { name: 'Loop clip' }).click()
  const film = page.getByLabel('Suggestion film')
  await expect.poll(() => film.evaluate((video: HTMLVideoElement) => !video.paused && video.currentTime)).toBeGreaterThan(time - 1.6)

  await card.focus()
  await page.keyboard.press('a')
  await expect(page.getByText('Contact added. Set its outcome in Review, then confirm the point.')).toBeVisible()
  const accepted = await getProject(request)
  expect(accepted.sets[0]!.rallies[0]!.confirmed).toBe(false)
  expect(accepted.sets[0]!.rallies[0]!.contacts).toHaveLength(set.rallies[0]!.contacts.length + 1)

  await page.getByRole('button', { name: 'Undo last decision' }).click()
  await expect(card).toBeVisible()
  expect((await getProject(request)).sets).toEqual(before.sets)
})
