import { expect, type APIRequestContext, type Page } from '@playwright/test'
import { readFileSync } from 'node:fs'
import { VIDEO } from './setup'

/** Makes a finished guide with one approved change through the API. */
export async function makeGuide(request: APIRequestContext) {
  const manual = 'Fold the sheet in half.\nOpen the pocket.\nClose the front.'
  const body = { title: 'Paper box', success_rule: 'It stays shut.', manual, consent: true }
  const { id } = await (await request.post('/api/tasks', { data: body })).json()
  const url = `/api/tasks/${id}`
  await request.put(`${url}/video`, { data: readFileSync(VIDEO) })
  await request.post(`${url}/analyze`)
  await expect.poll(async () => (await (await request.get(url)).json()).state).toBe('done')
  const text = { new_text: 'Tuck the end of the flap inside.', approval: 'approved' }
  await request.put(`${url}/answers/c1`, { data: { kind: 'required', reason: 'It opens again.' } })
  await request.put(`${url}/changes/c1`, { data: text })
  return (await (await request.post(`${url}/publish`)).json()) as { id: string; guide_id: string }
}

export const fits = (page: Page) =>
  page.evaluate(() => document.documentElement.scrollWidth <= document.documentElement.clientWidth)
