import { expect, test } from '@playwright/test'
import { fits } from './shared'

test('a visitor sees the example at once and can make a guide from it', async ({ page }, info) => {
  const problems: string[] = []
  page.on('pageerror', (error) => problems.push(error.message))
  // Blocked by the security header? The browser reports that in the console.
  page.on('console', (message) => message.type() === 'error' && problems.push(message.text()))
  await page.goto('/')
  await expect(page.getByText(/^MOCK example/)).toBeVisible()
  const video = page.locator('video').first()
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.readyState)).toBeGreaterThan(1)
  await page.screenshot({ path: info.outputPath('home.png'), fullPage: true })
  expect(await fits(page)).toBe(true)

  await page.getByRole('button', { name: 'Answer as the author' }).click()
  await expect(page.getByRole('heading', { name: 'Question 1 of 2' })).toBeVisible()
  await expect(page.getByText('This is your own copy of the example.')).toBeVisible()
  await page.getByLabel('Always needed').check()
  await page.getByLabel('What happens without it?').fill('The side falls open.')
  await page.getByRole('button', { name: 'Save and go on' }).click()
  await page.getByLabel('Just my habit').check()
  await page.getByRole('button', { name: 'Save and see changes' }).click()
  await page.getByRole('button', { name: 'Approve' }).click()
  await page.getByRole('button', { name: 'Make the guide' }).click()
  await expect(page.getByText('Version 1 of the guide is ready.')).toBeVisible()
  await page.screenshot({ path: info.outputPath('made.png'), fullPage: true })
  expect(problems).toEqual([])
})
