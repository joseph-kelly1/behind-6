import { expect, test } from '@playwright/test'
import { getProject, openApp, openView } from './helpers.ts'

test('a deleted playback copy is reported and rebuilt from the original', async ({ page, request }) => {
  const project = await getProject(request)
  const videoId = project.sets[0]!.videoId!
  await openApp(page)
  await openView(page, 'Backup')
  const film = page.getByTestId('film').filter({ hasText: 'Synthetic sample film' })
  await film.getByRole('button', { name: 'Delete playback copy' }).click()
  const confirm = film.getByRole('group', { name: 'Confirm deletion' })
  await expect(confirm).toContainText(`media/${videoId}/playback.mp4`)
  await expect(confirm).not.toContainText('source.mp4')
  await confirm.getByRole('button', { name: 'Delete these files' }).click()
  await expect(film).toContainText('Playback copy missing')

  await openView(page, 'Review')
  await expect(page.locator('.film-notice')).toContainText('playback copy was deleted')

  await openView(page, 'Backup')
  await film.getByRole('button', { name: 'Rebuild playback' }).click()
  await expect(film).not.toContainText('Playback copy missing', { timeout: 90_000 })
  expect((await request.get(`/api/video/${videoId}`)).status()).toBe(200)
})
