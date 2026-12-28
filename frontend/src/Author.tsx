import { useCallback, useEffect, useState } from 'react'
import { ApiError, call, type Task } from './api'
import { Approve } from './Approve'
import { useErrorText, useText } from './language'
import { Review } from './Review'
import { VideoPicker, videoPath, type Picked } from './VideoPicker'

export function Author({ id }: { id: string }) {
  const all = useText()
  const t = all.author
  const errorText = useErrorText()
  const [task, setTask] = useState<Task | null>(null)
  const [error, setError] = useState('')
  const [tab, setTab] = useState<'questions' | 'approve' | null>(null)
  const [picked, setPicked] = useState<Picked | null>(null)
  const [busy, setBusy] = useState(false)

  const attempt = useCallback(async (work: () => Promise<Task>) => {
    setError('')
    setBusy(true)
    try {
      setTask(await work())
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : 'other')
    } finally {
      setBusy(false)
    }
  }, [])

  useEffect(() => void attempt(() => call<Task>('GET', `/tasks/${id}`)), [attempt, id])

  const running = task?.state === 'running'
  useEffect(() => {
    if (!running) return
    const timer = setInterval(() => {
      call<Task>('GET', `/tasks/${id}`)
        .then((next) => {
          setTask(next)
          setError('')
        })
        .catch(() => setError('offline'))
    }, 1500)
    return () => clearInterval(timer)
  }, [running, id])

  if (!task) {
    return error ? (
      <>
        <p role="alert">{errorText(error)}</p>
        <button onClick={() => void attempt(() => call<Task>('GET', `/tasks/${id}`))}>{t.retry}</button>
      </>
    ) : (
      <p role="status">{t.loading}</p>
    )
  }

  const look = () => attempt(() => call<Task>('POST', `/tasks/${id}/analyze`))
  const replace = () =>
    attempt(async () => {
      await call<Task>('PUT', videoPath(id, picked!), picked!.file)
      return call<Task>('POST', `/tasks/${id}/analyze`)
    })
  const remove = async () => {
    if (!confirm(t.deleteConfirm)) return
    try {
      await call('DELETE', `/tasks/${id}`)
      location.hash = '#/'
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : 'other')
    }
  }

  const questions = task.items.length > 0
  const allAnswered = task.items.every((item) => item.decision)
  const current = tab ?? (questions && !allAnswered ? 'questions' : 'approve')
  const canLookAgain = !running && !questions

  return (
    <>
      <h1>{task.title}</h1>
      <p>{t.rule(task.success_rule)}</p>
      {task.mock && <p className="mock">{t.mock}</p>}
      {task.example && <p className="notice">{t.copy}</p>}
      {!task.mock && task.model && task.answered_at && (
        <p className="small">
          {(task.example ? t.savedResult : t.liveResult)(task.model, task.answered_at.slice(0, 10))}
        </p>
      )}
      {running && (
        <p role="status" className="notice">
          {t.running}
        </p>
      )}
      {task.state === 'failed' && (
        <div className="notice">
          <p>{t.failed[task.error as keyof typeof t.failed] ?? t.failed.other}</p>
          <p>{t.kept}</p>
        </div>
      )}
      {task.outcome === 'no_candidate' && <p className="notice">{t.noCandidate}</p>}
      {task.outcome === 'not_visible' && <p className="notice">{t.notVisible}</p>}
      {error && <p role="alert">{errorText(error)}</p>}

      {canLookAgain && (
        <details open={task.state !== 'done'}>
          <summary>{t.lookAgain}</summary>
          {task.duration_s !== null && (
            <button disabled={busy} onClick={() => void look()}>
              {t.sameVideo}
            </button>
          )}
          <VideoPicker onPick={setPicked} />
          <button disabled={busy || !picked} onClick={() => void replace()}>
            {t.otherVideo}
          </button>
        </details>
      )}

      {task.state === 'done' && (
        <>
          {questions && (
            <div role="group" aria-label={t.parts} className="row parts">
              <button aria-pressed={current === 'questions'} onClick={() => setTab('questions')}>
                {t.questions}
              </button>
              <button aria-pressed={current === 'approve'} onClick={() => setTab('approve')}>
                {t.approve}
              </button>
            </div>
          )}
          {current === 'questions' && questions ? (
            <Review task={task} onTask={setTask} onDone={() => setTab('approve')} />
          ) : (
            <Approve task={task} onTask={setTask} />
          )}
        </>
      )}

      <details className="end">
        <summary>{t.manage}</summary>
        <p>{t.link}</p>
        <button disabled={running} onClick={() => void remove()}>
          {t.delete}
        </button>
      </details>
    </>
  )
}
