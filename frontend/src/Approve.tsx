import { useState } from 'react'
import { ApiError, call, type Change, type Item, type Task } from './api'
import { useErrorText, useText } from './language'
import { NewStudy } from './Study'

export function Approve({ task, onTask }: { task: Task; onTask: (task: Task) => void }) {
  const all = useText()
  const t = all.approve
  const errorText = useErrorText()
  const [error, setError] = useState('')
  const proposed = task.items.filter((item) => item.change)
  const kept = task.items.filter((item) => !item.change)
  const count = (approval: string) => proposed.filter((i) => i.change?.approval === approval).length

  const send = async (method: string, path: string, body?: unknown) => {
    setError('')
    try {
      onTask(await call<Task>(method, `/tasks/${task.id}${path}`, body))
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : 'other')
    }
  }

  return (
    <section>
      <h2>{t.heading}</h2>
      {proposed.length === 0 && <p>{t.none}</p>}
      {proposed.map((item) => (
        <Proposal
          key={item.candidate.candidate_id}
          task={task}
          item={item}
          onChange={(change) => send('PUT', `/changes/${item.candidate.candidate_id}`, change)}
        />
      ))}
      {kept.length > 0 && (
        <>
          <h3>{t.kept}</h3>
          <ul>
            {kept.map(({ candidate, decision }) => (
              <li key={candidate.candidate_id}>
                {candidate.question} — {decision ? t.keptBecause[decision.kind] : t.notAnswered}
              </li>
            ))}
          </ul>
        </>
      )}
      <h3>{t.publishHeading}</h3>
      <p>{t.publishText(count('approved'), count('pending'))}</p>
      {task.mock && <p>{t.mockGuide}</p>}
      {error && <p role="alert">{errorText(error)}</p>}
      <button className="main" onClick={() => void send('POST', '/publish')}>
        {task.guide_version ? t.publishAgain : t.publish}
      </button>
      <p role="status">
        {task.guide_version !== null &&
          (task.guide_outdated ? t.outdated : t.published(task.guide_version))}
      </p>
      {task.guide_version !== null && (
        <>
          <p>
            <a href={`#/guide/${task.guide_id}`}>{t.openGuide}</a>
          </p>
          {!task.guide_outdated && <NewStudy task={task} />}
        </>
      )}
    </section>
  )
}

function Proposal(props: { task: Task; item: Item; onChange: (change: Change) => Promise<void> }) {
  const { task, item, onChange } = props
  const t = useText().approve
  const change = item.change!
  const decision = item.decision!
  const [text, setText] = useState(change.new_text)
  const [position, setPosition] = useState(change.position)
  const [busy, setBusy] = useState(false)
  const id = item.candidate.candidate_id
  const step = task.steps.findIndex((s) => s.step_id === item.candidate.step_id)
  const old = task.steps[step]?.text
  const replaces = item.candidate.kind === 'conflict' && decision.kind === 'required'
  const pending = change.approval === 'pending'

  const send = async (approval: Change['approval']) => {
    setBusy(true)
    await onChange({ new_text: text, position, approval })
    setBusy(false)
  }
  const addition = (
    <p className="new">
      {decision.condition && <strong>{t.when(decision.condition)} </strong>}
      {text || t.emptyText}
    </p>
  )

  return (
    <article aria-labelledby={`${id}-title`}>
      <h3 id={`${id}-title`}>
        {t.step(step + 1)}: {t.state[change.approval]}
      </h3>
      {item.candidate.kind === 'conflict' && <p>{t.conflict}</p>}
      <div className="pair">
        <div>
          <h4>{t.old}</h4>
          <p>{old}</p>
        </div>
        <div>
          <h4>{t.new}</h4>
          {!replaces && position === 'before' && addition}
          {replaces ? addition : <p>{old}</p>}
          {!replaces && position === 'after' && addition}
        </div>
      </div>
      <dl className="facts">
        {decision.reason && (
          <>
            <dt>{t.reason}</dt>
            <dd>{decision.reason}</dd>
          </>
        )}
        {decision.omission_result && (
          <>
            <dt>{t.omission}</dt>
            <dd>{decision.omission_result}</dd>
          </>
        )}
      </dl>
      {pending && (
        <>
          <div className="field">
            <label htmlFor={`${id}-text`}>{t.edit}</label>
            <textarea
              id={`${id}-text`}
              rows={2}
              maxLength={500}
              value={text}
              onChange={(e) => setText(e.target.value)}
            />
          </div>
          {!replaces && (
            <div className="field">
              <label htmlFor={`${id}-position`}>{t.position}</label>
              <select
                id={`${id}-position`}
                value={position}
                onChange={(e) => setPosition(e.target.value as Change['position'])}
              >
                <option value="after">{t.after}</option>
                <option value="before">{t.before}</option>
              </select>
            </div>
          )}
        </>
      )}
      <div className="row">
        {pending ? (
          <>
            <button className="main" disabled={busy || !text.trim()} onClick={() => void send('approved')}>
              {t.approve}
            </button>
            <button disabled={busy} onClick={() => void send('rejected')}>
              {t.reject}
            </button>
          </>
        ) : (
          <button disabled={busy} onClick={() => void send('pending')}>
            {t.undo}
          </button>
        )}
      </div>
    </article>
  )
}
