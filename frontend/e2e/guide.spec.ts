import { expect, test, type Page } from '@playwright/test'
import { fits, makeGuide } from './shared'

const seconds = (page: Page) => page.locator('video').evaluate((v: HTMLVideoElement) => v.currentTime)

test('a reader sees the steps, repeats a scene and can print', async ({ page, request }, info) => {
  const { guide_id } = await makeGuide(request)
  await page.goto(`/#/guide/${guide_id}`)
  await expect(page.getByText('Tuck the end of the flap inside.')).toBeVisible()
  // Only the changed line has a reason and a scene.
  await expect(page.getByText('Why:')).toHaveCount(1)
  const still = page.getByRole('img', { name: /^Scene/ })
  await expect(still).toHaveCount(1)
  await expect.poll(() => still.evaluate((i: HTMLImageElement) => i.naturalWidth)).toBeGreaterThan(0)
  await page.screenshot({ path: info.outputPath('guide.png'), fullPage: true })
  expect(await fits(page)).toBe(true)

  await page.getByRole('button', { name: /^Play the scene/ }).click()
  // The scene is about one second long. It has to go back to its start by itself.
  await expect.poll(() => seconds(page), { intervals: [50] }).toBeGreaterThan(2)
  await expect.poll(() => seconds(page), { intervals: [50] }).toBeLessThan(1.7)

  await page.emulateMedia({ media: 'print' })
  await expect(page.locator('video')).toBeHidden()
  await expect(page.locator('.scene img')).toBeVisible()
  await expect(page.getByRole('button', { name: 'Print' })).toBeHidden()
})
