import { expect, test } from '@playwright/test'
import { getMatchReport, getProject } from './helpers.ts'

test('competition rules warn without changing the score or blocking set completion', async ({ page, request }) => {
  const before = await getMatchReport(request)
  const [set] = (await getProject(request)).sets
  const score = before.sets[0]!

  await page.goto('/')
  const nav = page.getByRole('navigation', { name: 'Main views' })
  await nav.getByRole('button', { name: 'Team' }).click()
  await page.getByRole('button', { name: 'Use FIVB indoor rules' }).click()
  await expect(page.getByLabel('Substitutions per set')).toHaveValue('6')
  await expect.poll(async () => (await getProject(request)).rules?.substitutionsPerSet).toBe(6)

  await nav.getByRole('button', { name: 'Report' }).click()
  await page.getByLabel(/^Scorebook/).first().fill(String(score.homeScore))
  await page.getByLabel(/^Scorebook/).last().fill(String(score.awayScore))
  await page.getByRole('button', { name: 'Complete set after score check' }).click()
  await expect(page.getByText('This set is marked complete.')).toBeVisible()
  await expect(page.getByRole('list', { name: 'Rules warnings' })).toContainText(`${set!.name}: the set is marked complete`)

  await expect.poll(async () => (await getProject(request)).sets[0]!.complete).toBe(true)
  const after = await request.get(`/api/match-report?setId=${set!.id}`)
  const report = (await after.json()) as { sets: Array<{ homeScore: number; awayScore: number }>; warnings: Array<{ code: string }> }
  expect(report.warnings.map((warning) => warning.code)).toContain('setEndedEarly')
  expect([report.sets[0]!.homeScore, report.sets[0]!.awayScore]).toEqual([score.homeScore, score.awayScore])
})
