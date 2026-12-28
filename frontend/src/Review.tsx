import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ApiError, call, type Decision, type Item, type Kind, type Task } from './api'
import { Clip } from './Clip'
import { useErrorText, useText } from './language'

const KINDS: Kind[] = ['required', 'conditional', 'habit', 'unsure']
const EMPTY = { kind: null, reason: '', condition: '', omission_result: '' }

export function Review(props: { task: Task; onTask: (task: Task) => void; onDone: () => void }) {
  const { task, onTask, onDone } = props
  const t = useText().review
  const open = task.items.findIndex((item) => !item.decision)
  const [index, setIndex] = useState(Math.max(0, open))
  const item = task.items[index]
  const last = index === task.items.length - 1

  return (
    <>
      <nav aria-label={t.all} className="row">
        {task.items.map((one, n) => (
          <button
            key={one.candidate.candidate_id}
            aria-current={n === index ? 'step' : undefined}
            onClick={() => setIndex(n)}
          >
            {n + 1} · {one.decision ? t.answered : t.open}
          </button>
        ))}
      </nav>
      <Question
        key={item.candidate.candidate_id}
        task={task}
        item={item}
        heading={t.position(index + 1, task.items.length)}
        last={last}
        onSaved={(next) => {
          onTask(next)
          if (last) onDone()
          else setIndex(index + 1)
        }}
      />
    </>
  )
}

function Question(props: {
  task: Task
  item: Item
  heading: string
  last: boolean
  onSaved: (task: Task) => void
}) {
  const { task, item, heading, last, onSaved } = props
  const all = useText()
  const t = all.review
  const errorText = useErrorText()
  const top = useRef<HTMLHeadingElement>(null)
  const [answer, setAnswer] = useState<Omit<Decision, 'kind'> & { kind: Kind | null }>(
    item.decision ?? EMPTY,
  )
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const step = task.steps.findIndex((s) => s.step_id === item.candidate.step_id)
  const conflict = item.candidate.kind === 'conflict'
  const set = (change: Partial<typeof answer>) => setAnswer({ ...answer, ...change })
  const useful = answer.kind === 'required' || answer.kind === 'conditional'

  // Keyboard and screen reader users start at the new question.
  useEffect(() => top.current?.focus(), [])

  const save = async (event: FormEvent) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    // Text typed for another choice is not saved with this one.
    const body = {
      ...answer,
      reason: useful ? answer.reason : '',
      condition: answer.kind === 'conditional' ? answer.condition : '',
      omission_result: useful ? answer.omission_result : '',
    }
    try {
      const path = `/tasks/${task.id}/answers/${item.candidate.candidate_id}`
      onSaved(await call<Task>('PUT', path, body))
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : 'other')
      setBusy(false)
    }
  }

  return (
    <section>
      <h2 ref={top} tabIndex={-1}>
        {heading}
      </h2>
      <p id="question" className="question">
        {item.candidate.question}
      </p>
      <div className="pair">
        <div>
          {item.clip_ms ? (
            <Clip src={`/api/tasks/${task.id}/video`} range={item.clip_ms} />
          ) : (
            <p>{t.noScene}</p>
          )}
          {item.seen && (
            <dl className="facts">
              <dt>{t.seen}</dt>
              <dd>{item.seen}</dd>
              {(item.before || item.after) && (
                <>
                  <dt>{t.beforeAfter}</dt>
                  <dd>
                    {item.before || '?'} → {item.after || '?'}
                  </dd>
                </>
              )}
            </dl>
          )}
        </div>
        <form onSubmit={(event) => void save(event)}>
          <h3>{t.line(step + 1)}</h3>
          <blockquote>{task.steps[step]?.text}</blockquote>
          <details>
            <summary>{t.whole}</summary>
            <ol>
              {task.steps.map((s) => (
                <li key={s.step_id} aria-current={s.step_id === item.candidate.step_id || undefined}>
                  {s.text}
                </li>
              ))}
            </ol>
          </details>
          {conflict && <p className="notice">{t.conflict}</p>}
          <fieldset aria-labelledby="question">
            {KINDS.map((kind) => (
              <label className="check" key={kind}>
                <input
                  type="radio"
                  name="kind"
                  required
                  checked={answer.kind === kind}
                  onChange={() => set({ kind })}
                />
                <span>{t.kinds[kind]}</span>
              </label>
            ))}
          </fieldset>
          {answer.kind === 'conditional' && (
            <div className="field">
              <label htmlFor="condition">{t.condition}</label>
              <input
                id="condition"
                required
                maxLength={500}
                placeholder={t.conditionExample}
                value={answer.condition}
                onChange={(e) => set({ condition: e.target.value })}
              />
            </div>
          )}
          {useful && (
            <>
              <div className="field">
                <label htmlFor="reason">
                  {answer.kind === 'required' ? t.reason : t.reasonOptional}
                </label>
                <textarea
                  id="reason"
                  rows={2}
                  required={answer.kind === 'required'}
                  maxLength={500}
                  value={answer.reason}
                  onChange={(e) => set({ reason: e.target.value })}
                />
              </div>
              <div className="field">
                <label htmlFor="omission">{t.omission}</label>
                <textarea
                  id="omission"
                  rows={2}
                  maxLength={500}
                  value={answer.omission_result}
                  onChange={(e) => set({ omission_result: e.target.value })}
                />
              </div>
            </>
          )}
          {answer.kind && <p className="small">{t.effect[answer.kind]}</p>}
          {error && <p role="alert">{errorText(error)}</p>}
          <button className="main" disabled={busy}>
            {last ? t.saveLast : t.save}
          </button>
        </form>
      </div>
    </section>
  )
}
