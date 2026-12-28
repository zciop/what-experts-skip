import { expect, test, type Page } from '@playwright/test'
import { VIDEO } from './setup'

const STEPS = ['Fold the sheet in half.', 'Open the pocket.', 'Close the front.']

async function register(page: Page) {
  await page.goto('/')
  await page.getByLabel('Task name').fill('Paper box')
  await page.getByLabel('When is it finished correctly?').fill('It stays shut.')
  await page.getByLabel('Your instructions').fill(STEPS.join('\n'))
  await page.getByLabel('Video of you doing the task').setInputFiles(VIDEO)
  await page.getByLabel(/I agree/).check()
  await page.getByRole('button', { name: 'Look for missing steps' }).click()
  await expect(page.getByRole('heading', { name: 'Question 1 of 3' })).toBeVisible({ timeout: 20_000 })
}

const fits = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)

test('register, answer, approve and make the guide', async ({ page, request }, info) => {
  const problems: string[] = []
  page.on('pageerror', (error) => problems.push(error.message))
  await register(page)
  await expect(page.getByText('MOCK: these questions are made up.')).toBeVisible()
  await expect(page.locator('blockquote')).toHaveText(STEPS[0])
  await page.screenshot({ path: info.outputPath('question.png') })

  // The scene stops at its end by itself.
  await page.getByRole('button', { name: 'Play the scene' }).click()
  const video = page.locator('video')
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.currentTime)).toBeGreaterThan(1.8)
  await expect.poll(() => video.evaluate((v: HTMLVideoElement) => v.paused)).toBe(true)
  expect(await video.evaluate((v: HTMLVideoElement) => v.currentTime)).toBeLessThan(2.6)

  await page.getByLabel('Always needed').check()
  await page.getByLabel('What happens without it?').fill('The flap opens again.')
  await page.getByRole('button', { name: 'Save and go on' }).click()

  await expect(page.getByRole('heading', { name: 'Question 2 of 3' })).toBeFocused()
  await page.getByLabel('Just my habit').check()
  await page.getByRole('button', { name: 'Save and go on' }).click()

  await expect(page.getByText('This is not a missing step.')).toBeVisible()
  await page.getByLabel('Needed only in some cases').check()
  await page.getByLabel('When is it needed?').fill('with thick paper')
  await page.getByRole('button', { name: 'Save and see changes' }).click()

  const first = page.getByRole('article', { name: /^Step 1/ })
  await first.getByLabel('Sentence').fill('Tuck the end of the flap inside.')
  await page.screenshot({ path: info.outputPath('approve.png'), fullPage: true })
  await first.getByRole('button', { name: 'Approve' }).click()
  await expect(first.getByRole('heading', { name: 'Step 1: approved' })).toBeVisible()
  await expect(page.getByText('1 still waiting for you will be left out.')).toBeVisible()
  await page.getByRole('button', { name: 'Make the guide' }).click()
  await expect(page.getByText('Version 1 of the guide is ready.')).toBeVisible()
  expect(await fits(page)).toBe(true)

  // Only the approved sentence was added. Everything else is as the author wrote it.
  const id = page.url().split('/').pop()
  const task = await (await request.get(`/api/tasks/${id}`)).json()
  const guide = await (await request.get(`/api/guides/${task.guide_id}`)).json()
  const lines = guide.steps.flatMap((s: { parts: { text: string }[] }) => s.parts.map((p) => p.text))
  expect(lines).toEqual([STEPS[0], 'Tuck the end of the flap inside.', STEPS[1], STEPS[2]])

  await first.getByRole('button', { name: 'Undo' }).click()
  await expect(page.getByText('You changed something after making the guide.')).toBeVisible()
  expect(problems).toEqual([])
})

test('an answer can be given with the keyboard alone', async ({ page }) => {
  await register(page)
  const reach = async (name: string, forward = true) => {
    for (let i = 0; i < 40; i++) {
      const found = await page.evaluate(() => {
        const e = document.activeElement as HTMLInputElement
        return e.labels?.[0]?.textContent ?? e.textContent
      })
      if (found === name) return
      await page.keyboard.press(forward ? 'Tab' : 'Shift+Tab')
    }
    throw new Error(`${name} cannot be reached`)
  }
  await reach('Always needed')
  await page.keyboard.press('Space')
  await reach('What happens without it?')
  await page.keyboard.type('It opens.')
  await reach('Save and go on')
  await page.keyboard.press('Enter')
  await expect(page.getByRole('heading', { name: 'Question 2 of 3' })).toBeFocused()
})

test('large text in Korean still fits the width', async ({ page }) => {
  // Set directly, because the security header blocks added style tags.
  const enlarge = () => page.evaluate(() => void (document.documentElement.style.fontSize = '200%'))
  await register(page)
  await page.getByRole('button', { name: '한국어' }).click()
  await expect(page.getByRole('heading', { name: '질문 1 / 3' })).toBeVisible()
  await enlarge()
  expect(await fits(page)).toBe(true)
  await page.goto('/')
  await enlarge()
  expect(await fits(page)).toBe(true)
})
