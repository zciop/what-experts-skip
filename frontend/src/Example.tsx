import { useEffect, useState } from 'react'
import { ApiError, call, type Range, type Task } from './api'
import { Clip } from './Clip'
import { useErrorText, useText } from './language'

type Saved = {
  title: string
  success_rule: string
  steps: { step_id: string; text: string }[]
  question: string | null
  step_id: string | null
  clip_ms: Range | null
  questions: number
  mock: boolean
  model: string
  answered_at: string
}

/** The saved example. It needs no key and sends nothing to the model. */
export function Example() {
  const all = useText()
  const t = all.example
  const errorText = useErrorText()
  const [saved, setSaved] = useState<Saved | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    let current = true
    call<Saved>('GET', '/example')
      .then((next) => current && setSaved(next))
      .catch(() => {}) // The page above already says when the server is offline.
    return () => {
      current = false
    }
  }, [])

  if (!saved) return null

  const start = async () => {
    setBusy(true)
    setError('')
    try {
      const { id } = await call<Task>('POST', '/example')
      location.hash = `#/task/${id}`
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : 'other')
      setBusy(false)
    }
  }

  return (
    <section aria-labelledby="example">
      <h2 id="example">{t.heading}</h2>
      <p className={saved.mock ? 'mock' : 'notice'}>
        {saved.mock ? t.mock : t.real(saved.model, saved.answered_at.slice(0, 10))}
      </p>
      <div className="pair">
        <div>
          <h3>{saved.title}</h3>
          <p>{all.author.rule(saved.success_rule)}</p>
          <ol>
            {saved.steps.map((step) => (
              <li key={step.step_id} aria-current={step.step_id === saved.step_id ? 'step' : undefined}>
                {step.text}
              </li>
            ))}
          </ol>
        </div>
        <div>
          {saved.question && <p className="question">{saved.question}</p>}
          {saved.clip_ms && <Clip src="/api/example/video" range={saved.clip_ms} />}
          <p>{t.explain(saved.questions)}</p>
          <button className="main" disabled={busy} onClick={() => void start()}>
            {t.start}
          </button>
          {error && <p role="alert">{errorText(error)}</p>}
        </div>
      </div>
    </section>
  )
}
