import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import App from './App'
import { text } from './text'

const task = {
  id: 'a',
  title: 'Box',
  success_rule: 'It stays shut.',
  steps: [{ step_id: 's1', text: 'Fold.' }],
  state: 'done',
  error: null,
  duration_s: 6,
  outcome: 'no_candidate',
  mock: false,
  example: false,
  model: null,
  answered_at: null,
  items: [],
  guide_id: 'g',
  guide_version: null,
  guide_outdated: false,
}

function serve(answers: Record<string, unknown>) {
  const fetch = vi.fn(async (url: string) =>
    url in answers ? Response.json(answers[url]) : Response.json({ detail: 'not_found' }, { status: 404 }),
  )
  vi.stubGlobal('fetch', fetch)
}

beforeEach(() => {
  vi.stubGlobal('scrollTo', vi.fn())
  localStorage.clear()
  location.hash = ''
})
afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})

test('starts in English, switches to Korean and remembers it', async () => {
  serve({ '/api/status': { api_key_set: false } })
  render(<App />)
  expect(await screen.findByText(/^MOCK mode:/)).toBeTruthy()
  expect(document.documentElement.lang).toBe('en')
  fireEvent.click(screen.getByRole('button', { name: '한국어' }))
  expect(screen.getByText(text.ko.register.mock)).toBeTruthy()
  cleanup()
  render(<App />)
  expect(document.documentElement.lang).toBe('ko')
})

test('no question is never shown as a complete manual', async () => {
  serve({ '/api/status': { api_key_set: true }, '/api/tasks/a': task })
  location.hash = '#/task/a'
  render(<App />)
  expect(await screen.findByText(/does not mean the instructions are complete/)).toBeTruthy()
})

test.each([
  ['timeout', 'The AI model took too long to answer.'],
  ['over_budget', 'The spending limit is reached, so nothing was sent.'],
  ['something_new', 'Something went wrong during the search.'],
])('failure %s has its own message and can be retried', async (error, message) => {
  const failed = { ...task, state: 'failed', outcome: null, error }
  serve({ '/api/status': { api_key_set: true }, '/api/tasks/a': failed })
  location.hash = '#/task/a'
  render(<App />)
  expect(await screen.findByText(message)).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Look at the same video again' })).toBeTruthy()
})

test('a wrong link says so', async () => {
  serve({ '/api/status': { api_key_set: true } })
  location.hash = '#/task/unknown'
  render(<App />)
  expect(await screen.findByText(/does not exist/)).toBeTruthy()
})

const saved = {
  title: 'Tray',
  success_rule: 'It holds.',
  steps: [{ step_id: 's1', text: 'Fold.' }],
  question: 'What if you do not tuck it in?',
  step_id: 's1',
  clip_ms: null,
  questions: 1,
  mock: false,
  model: 'some-model',
  answered_at: '2027-02-01T00:00:00.000+00:00',
}

test.each([
  [false, /^Saved real result: some-model answered this on 2027-02-01/],
  [true, /^MOCK example/],
])('the example says where its question comes from (mock: %s)', async (mock, message) => {
  serve({ '/api/status': { api_key_set: true }, '/api/example': { ...saved, mock } })
  render(<App />)
  expect(await screen.findByText(message)).toBeTruthy()
  expect(screen.queryByText(mock ? /^Saved real/ : /^MOCK/)).toBeNull()
})

test.each([
  [true, /^Saved result from some-model/],
  [false, /^Live result from some-model/],
])('saved and live results are told apart (example: %s)', async (example, message) => {
  const done = { ...task, example, model: 'some-model', answered_at: saved.answered_at }
  serve({ '/api/status': { api_key_set: true }, '/api/tasks/a': done })
  location.hash = '#/task/a'
  render(<App />)
  expect(await screen.findByText(message)).toBeTruthy()
})
