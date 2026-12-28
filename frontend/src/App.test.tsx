import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, expect, test, vi } from 'vitest'
import App from './App'

const ready = { database: true, ffmpeg: true, api_key_set: false }

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('starts in English and switches to Korean', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => Response.json(ready)))
  render(<App />)
  expect(await screen.findByText('Not measured')).toBeTruthy()
  expect(document.documentElement.lang).toBe('en')
  fireEvent.click(screen.getByRole('button', { name: '한국어' }))
  expect(screen.getByText('미측정')).toBeTruthy()
  expect(document.documentElement.lang).toBe('ko')
})

test('a server failure is shown and can be retried', async () => {
  const fetch = vi
    .fn()
    .mockResolvedValueOnce(new Response('', { status: 502 }))
    .mockResolvedValueOnce(Response.json(ready))
  vi.stubGlobal('fetch', fetch)
  render(<App />)
  fireEvent.click(await screen.findByRole('button', { name: 'Try again' }))
  expect(await screen.findByText('Not set')).toBeTruthy()
})
