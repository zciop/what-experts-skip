import { expect, test, type Page } from '@playwright/test'
import { fits, makeGuide } from './shared'

const later = new Date(Date.now() + 30 * 86400_000).toISOString().slice(0, 10)

async function agree(page: Page) {
  await page.getByLabel('Never or a few times').check()
  await page.getByLabel(/never folded this one/).check()
  await page.getByLabel(/I agree to take part/).check()
  await page.getByRole('button', { name: 'Open the instructions' }).click()
  await expect(page.getByText('Fold the sheet in half.')).toBeVisible()
}

async function answer(page: Page) {
  for (const group of await page.getByRole('group').filter({ has: page.getByLabel('No', { exact: true }) }).all())
    await group.getByLabel('No', { exact: true }).check()
  await page.getByLabel(/unfold and redo/).fill('1')
  await page.getByLabel(/want to ask/).fill('0')
  await page.getByRole('button', { name: 'Send answers' }).click()
}

async function makeStudy(page: Page, limit = '10') {
  const { id } = await makeGuide(page.request)
  await page.goto(`/#/task/${id}`)
  await page.getByRole('button', { name: '2. Approve changes' }).click()
  await page.getByText('Test the guide with beginners').click()
  await page.getByLabel('Time limit (minutes)').fill(limit)
  await page.getByLabel('Number of links').fill('2')
  await page.getByLabel('Delete photos after').fill(later)
  await expect(page.getByLabel(/^Practice run/)).toBeChecked()
  await page.getByRole('button', { name: 'Make the links' }).click()
  await expect(page.getByText('Not measured.')).toBeVisible()
  const studyId = page.url().split('/').pop()
  return (await page.request.get(`/api/studies/${studyId}`)).json()
}

test('from the first link to the results', async ({ page, browser }, info) => {
  page.on('dialog', (dialog) => void dialog.accept())
  const study = await makeStudy(page)
  const picture = await page.screenshot({ type: 'jpeg' })
  const photo = { name: 'p.jpg', mimeType: 'image/jpeg', buffer: picture }

  // First person: loses the connection while pressing the button, and reloads the page.
  await page.goto(`/#/trial/${study.codes[0].code}`)
  await expect(page.getByText('PRACTICE RUN')).toBeVisible()
  await page.screenshot({ path: info.outputPath('consent.png'), fullPage: true })
  await agree(page)
  await page.reload()
  await expect(page.getByText('Fold the sheet in half.')).toBeVisible()
  await page.screenshot({ path: info.outputPath('trial.png'), fullPage: true })
  expect(await fits(page)).toBe(true)
  await page.route('**/finish', (route) => route.abort())
  await page.getByRole('button', { name: 'I am finished' }).click()
  await expect(page.getByText('Your time is stopped.')).toBeVisible()
  await expect(page.getByText('Fold the sheet in half.')).toBeHidden()
  await page.unroute('**/finish')
  await expect(page.getByText('Your time is saved.')).toBeVisible({ timeout: 10_000 })
  await page.getByLabel(/^From above/).setInputFiles(photo)
  await expect(page.getByText('From above — sent')).toBeVisible()
  await page.getByLabel(/^From the side/).setInputFiles(photo)
  await answer(page)
  await expect(page.getByText('Everything is saved.')).toBeVisible()

  // The same link on another device is refused.
  const other = await browser.newContext()
  const second = await other.newPage()
  second.on('dialog', (dialog) => void dialog.accept())
  await second.goto(`/#/trial/${study.codes[0].code}`)
  await expect(second.getByText('already opened in another browser')).toBeVisible()

  // Second person: gives up. No photos are asked for.
  await second.goto(`/#/trial/${study.codes[1].code}`)
  await agree(second)
  await second.getByRole('button', { name: 'I give up' }).click()
  await expect(second.getByText('You stopped.')).toBeVisible()
  await expect(second.getByText('Two photos')).toBeHidden()
  await answer(second)
  await expect(second.getByText('Everything is saved.')).toBeVisible()
  await other.close()

  await page.goto(`/#/study/${study.id}`)
  await expect(page.getByText('1 waiting for a grade.')).toBeVisible()
  await expect(page.getByText('Not measured.')).toBeVisible()
  await page.goto(`/#/grade/${study.grader_key}`)
  await expect(page.getByRole('img')).toHaveCount(2)
  await page.getByRole('button', { name: 'Finished correctly' }).click()
  await expect(page.getByText('Nothing to grade right now.')).toBeVisible()

  await page.goto(`/#/study/${study.id}`)
  await expect(page.getByText('PRACTICE RUN: these numbers are not a result.')).toBeVisible()
  // Two people can land in the same group by chance, so look at both groups together.
  const { results } = await (await page.request.get(`/api/studies/${study.id}`)).json()
  const both = [results.control, results.treatment]
  const sum = (pick: (r: (typeof both)[0]) => number) => both.reduce((all, r) => all + pick(r), 0)
  expect([sum((r) => r.people), sum((r) => r.successes), sum((r) => r.outcomes.gave_up ?? 0)]).toEqual([2, 1, 1])
  const row = page.getByRole('row', { name: /^Finished correctly without help/ })
  for (const r of both) await expect(row).toContainText(`${r.successes} / ${r.people}`)
  await expect(page.locator('figure circle')).toHaveCount(2)
  await page.screenshot({ path: info.outputPath('results.png'), fullPage: true })
  expect(await fits(page)).toBe(true)
})

test('the time runs out by itself and a withdrawal deletes the person', async ({ page }) => {
  page.on('dialog', (dialog) => void dialog.accept())
  const study = await makeStudy(page, '1')
  await page.clock.install()
  await page.goto(`/#/trial/${study.codes[0].code}`)
  await agree(page)
  await page.clock.runFor(61_000)
  await expect(page.getByText('The time is over.')).toBeVisible()
  await page.locator('summary', { hasText: 'Withdraw from the test' }).click()
  await page.getByRole('button', { name: 'Withdraw from the test' }).click()
  await expect(page.getByText('Your data is deleted.')).toBeVisible()
  const after = await (await page.request.get(`/api/studies/${study.id}`)).json()
  expect([after.withdrawn, after.codes.length]).toEqual([1, 1])
})
