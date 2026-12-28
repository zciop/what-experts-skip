import { useCallback, useEffect, useState, type FormEvent } from 'react'
import { ApiError, call, type Task } from './api'
import { useErrorText, useText } from './language'

type Group = 'control' | 'treatment'
type Result = {
  people: number
  successes: number
  mean_s: number | null
  mean_checked_s: number | null
  points: { seconds: number; success: boolean; unverified: boolean }[]
  outcomes: Record<string, number>
  helped: number
  unverified: number
  device_problems: number
  late_reports: number
  late_mistakes: number
  refolds: number[]
  questions: number[]
}
type Overview = {
  id: string
  grader_key: string
  title: string
  limit_s: number
  delete_by: string
  rehearsal: boolean
  mock: boolean
  codes: { code: string; state: string }[]
  withdrawn: number
  ungraded: number
  results: Record<Group, Result> | null
}
const GROUPS: Group[] = ['control', 'treatment']
const link = (page: string, id: string) => `${location.origin}${location.pathname}#/${page}/${id}`

export function NewStudy({ task }: { task: Task }) {
  const t = useText().study
  const errorText = useErrorText()
  const [error, setError] = useState('')
  const create = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const body = {
      limit_s: Math.round(Number(form.get('limit')) * 60),
      people: Number(form.get('people')),
      delete_by: form.get('delete_by'),
      rehearsal: form.get('rehearsal') === 'on',
    }
    try {
      const study = await call<Overview>('POST', `/tasks/${task.id}/studies`, body)
      location.hash = `#/study/${study.id}`
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : 'other')
    }
  }
  return (
    <details>
      <summary>{t.create}</summary>
      <p>{t.createText}</p>
      <form onSubmit={(event) => void create(event)}>
        <div className="field">
          <label htmlFor="limit">{t.limitLabel}</label>
          <p className="small">{t.limitHelp}</p>
          <input id="limit" name="limit" type="number" min={1} max={120} step="any" required />
        </div>
        <div className="field">
          <label htmlFor="people">{t.people}</label>
          <input id="people" name="people" type="number" min={2} max={60} required />
        </div>
        <div className="field">
          <label htmlFor="delete_by">{t.deleteBy}</label>
          <input id="delete_by" name="delete_by" type="date" required />
        </div>
        <label className="check">
          <input type="checkbox" name="rehearsal" defaultChecked={task.mock} />
          <span>{t.rehearsal}</span>
        </label>
        {error && <p role="alert">{errorText(error)}</p>}
        <button className="main">{t.createButton}</button>
      </form>
    </details>
  )
}

export function Study({ id }: { id: string }) {
  const t = useText().study
  const errorText = useErrorText()
  const [study, setStudy] = useState<Overview | null>(null)
  const [error, setError] = useState('')
  const [copied, setCopied] = useState('')

  const attempt = useCallback(async (method: string, path: string, body?: unknown) => {
    try {
      setStudy(await call<Overview>(method, path, body))
      setError('')
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : 'other')
    }
  }, [])
  useEffect(() => void attempt('GET', `/studies/${id}`), [attempt, id])

  if (!study) return error ? <p role="alert">{errorText(error)}</p> : <p role="status">{t.loading}</p>
  const copy = async (name: string, value: string) => {
    try {
      await navigator.clipboard.writeText(value)
      setCopied(name)
    } catch {
      prompt(t.copyByHand, value)
    }
  }
  const remove = async () => {
    if (!confirm(t.deleteConfirm)) return
    try {
      await call('DELETE', `/studies/${id}`)
      location.hash = '#/'
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : 'other')
    }
  }

  return (
    <>
      <h1>{t.heading(study.title)}</h1>
      {study.rehearsal && <p className="mock">{t.rehearsalMark}</p>}
      <p>{t.facts(study.limit_s / 60, study.delete_by)}</p>
      <div className="row">
        <button onClick={() => void attempt('GET', `/studies/${id}`)}>{t.refresh}</button>
        <button onClick={() => void attempt('POST', `/studies/${id}/people`, { count: 1 })}>{t.addPerson}</button>
      </div>
      {error && <p role="alert">{errorText(error)}</p>}

      <h2>{t.links}</h2>
      <p>{t.linksText}</p>
      <ol className="links">
        {study.codes.map(({ code, state }, n) => (
          <li key={code}>
            <span>{t.states[state as keyof typeof t.states]}</span>
            <button
              aria-label={`${t.copy} ${n + 1}`}
              onClick={() => void copy(code, link('trial', code))}
            >
              {copied === code ? t.copied : t.copy}
            </button>
          </li>
        ))}
      </ol>
      {study.withdrawn > 0 && <p>{t.withdrawn(study.withdrawn)}</p>}

      <h2>{t.grading}</h2>
      <p>{t.gradingText(study.ungraded)}</p>
      <button onClick={() => void copy('grader', link('grade', study.grader_key))}>
        {copied === 'grader' ? t.copied : t.copyGrader}
      </button>

      <h2>{t.results}</h2>
      {study.results ? <Results results={study.results} study={study} /> : <p>{t.notMeasured}</p>}

      <details className="end">
        <summary>{t.delete}</summary>
        <p>{t.deleteText}</p>
        <button onClick={() => void remove()}>{t.delete}</button>
      </details>
    </>
  )
}

function Results({ results, study }: { results: Record<Group, Result>; study: Overview }) {
  const t = useText().study
  const seconds = (value: number | null) => (value === null ? '–' : t.seconds(Math.round(value)))
  const [control, treatment] = GROUPS.map((g) => results[g].mean_s)
  const rows: [string, (r: Result) => string][] = [
    [t.rows.mean, (r) => seconds(r.mean_s)],
    [t.rows.success, (r) => `${r.successes} / ${r.people}`],
    [t.rows.meanChecked, (r) => seconds(r.mean_checked_s)],
    [t.rows.unverified, (r) => String(r.unverified)],
    [t.rows.timeout, (r) => String(r.outcomes.timeout ?? 0)],
    [t.rows.gaveUp, (r) => String(r.outcomes.gave_up ?? 0)],
    [t.rows.lost, (r) => String(r.outcomes.lost ?? 0)],
    [t.rows.helped, (r) => String(r.helped)],
    [t.rows.lateMistakes, (r) => String(r.late_mistakes)],
    [t.rows.refolds, (r) => r.refolds.join(', ') || '–'],
    [t.rows.questions, (r) => r.questions.join(', ') || '–'],
    [t.rows.device, (r) => String(r.device_problems)],
    [t.rows.lateReports, (r) => String(r.late_reports)],
  ]
  return (
    <>
      {study.rehearsal && <p className="mock">{t.rehearsalResult}</p>}
      {control !== null && treatment !== null && (
        <p className="question">{t.difference(Math.round(control - treatment))}</p>
      )}
      <p>{t.small}</p>
      <Dots results={results} limit={study.limit_s} />
      <div className="scroll">
        <table>
          <thead>
            <tr>
              <td />
              {GROUPS.map((g) => (
                <th key={g} scope="col">
                  {t.groups[g]}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map(([name, value]) => (
              <tr key={name}>
                <th scope="row">{name}</th>
                {GROUPS.map((g) => (
                  <td key={g}>{value(results[g])}</td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </>
  )
}

/** One mark per person: filled = finished correctly, hollow = counted as the limit. */
function Dots({ results, limit }: { results: Record<Group, Result>; limit: number }) {
  const t = useText().study
  const [left, width] = [12, 576]
  return (
    <figure>
      <svg viewBox="0 0 600 150" role="img" aria-label={t.chart}>
        {GROUPS.map((group, row) => {
          const y = 45 + row * 60
          const used = new Map<number, number>()
          return (
            <g key={group}>
              <text x={left} y={y - 24}>
                {t.groups[group]}
              </text>
              <line x1={left} x2={left + width} y1={y + 8} y2={y + 8} />
              {results[group].points.map((point, n) => {
                const x = left + (point.seconds / limit) * width
                const slot = Math.round(x / 10)
                const level = used.get(slot) ?? 0
                used.set(slot, level + 1)
                return (
                  <circle
                    key={n}
                    cx={Math.min(left + width - 5, x)}
                    cy={y + 8 - (level % 4) * 6}
                    r={5}
                    className={point.success ? 'full' : 'hollow'}
                  />
                )
              })}
            </g>
          )
        })}
        <text x={left} y={146}>
          0
        </text>
        <text x={left + width} y={146} textAnchor="end">
          {t.seconds(limit)}
        </text>
      </svg>
      <figcaption className="small">{t.chartHelp}</figcaption>
    </figure>
  )
}
