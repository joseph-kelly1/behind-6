import { expect, test } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { join } from 'node:path'

function fixture(name: string): unknown {
  const root = process.env.BEHIND6_E2E_ROOT ?? join(process.cwd(), '..')
  return JSON.parse(readFileSync(join(root, 'fixtures', 'season', name), 'utf8'))
}

test('season measures filter by team, show contributing plays and export CSV', async ({ page }) => {
  const imported = await page.request.post('/api/season/import', {
    data: {
      tournament: 'North Shore Invitational',
      imports: [
        { matchKey: 'game-a', project: fixture('tournament-match-a.json') },
        { matchKey: 'game-b', project: fixture('tournament-match-b.json') },
      ],
    },
  })
  expect(imported.status()).toBe(200)

  await page.goto('/')
  await page.getByRole('navigation', { name: 'Main views' }).getByRole('button', { name: 'Season' }).click()
  await page.getByText('Team and player measures').click()
  await page.getByRole('combobox', { name: 'Our team' }).selectOption({ label: 'North Shore (2 matches)' })
  await expect(page.getByTestId('season-counts')).toContainText('2 matches, 4 sets')
  await expect(page.getByRole('table', { name: 'Included matches' }).locator('tbody tr')).toHaveCount(2)

  await page.getByRole('button', { name: 'Show plays for Side-out rate' }).click()
  await expect(page.getByRole('region', { name: 'Contributing plays' })).toContainText('Needs its match backup')
  await expect(page.getByRole('img', { name: 'Season attack paths' })).toBeVisible()

  await page.getByText('Match dates').click()
  await page.getByLabel('Match date for North Shore Invitational match one').fill('2026-11-07')
  await page.getByRole('button', { name: 'Save date for North Shore Invitational match one' }).click()
  await expect(page.getByRole('table', { name: 'Included matches' })).toContainText('2026-11-07')

  const download = page.waitForEvent('download')
  await page.getByRole('link', { name: 'Download season CSV' }).click()
  const path = await (await download).path()
  const csv = readFileSync(path, 'utf8')
  expect(csv).toContain('teamMeasure,Side-out rate')
  expect(csv).toContain('playerName,playerNumber,matches,record')
})
