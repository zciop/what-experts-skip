import { useEffect, useState } from 'react'
import { ApiError, call } from './api'
import { useErrorText, useText } from './language'

type View = {
  title: string
  success_rule: string
  rehearsal: boolean
  total: number
  left: number
  ref: string | null
}

/** Shows only photos and the finishing rule. The group is never sent to this page. */
export function Grade({ id }: { id: string }) {
  const t = useText().grade
  const errorText = useErrorText()
  const [view, setView] = useState<View | null>(null)
  const [error, setError] = useState('')
  const attempt = (work: Promise<View>) =>
    work
      .then((next) => {
        setView(next)
        setError('')
      })
      .catch((problem) => setError(problem instanceof ApiError ? problem.message : 'other'))
  useEffect(() => void attempt(call<View>('GET', `/grading/${id}`)), [id])

  if (!view) return error ? <p role="alert">{errorText(error)}</p> : <p role="status">{t.loading}</p>
  return (
    <>
      <h1>{t.heading(view.title)}</h1>
      {view.rehearsal && <p className="mock">{t.rehearsal}</p>}
      <p className="question">{t.rule(view.success_rule)}</p>
      <p role="status">{view.ref ? t.left(view.left, view.total) : t.nothing}</p>
      {view.ref && (
        <>
          <div className="pair">
            {(['top', 'angle'] as const).map((name) => (
              <img
                key={`${view.ref}-${name}`}
                src={`/api/grading/${id}/${view.ref}/${name}`}
                alt={t.photo[name]}
              />
            ))}
          </div>
          <div className="row">
            {(['complete', 'incomplete', 'unclear'] as const).map((grade) => (
              <button
                key={grade}
                onClick={() => void attempt(call<View>('POST', `/grading/${id}/${view.ref}`, { grade }))}
              >
                {t.grades[grade]}
              </button>
            ))}
          </div>
        </>
      )}
      {error && <p role="alert">{errorText(error)}</p>}
    </>
  )
}
