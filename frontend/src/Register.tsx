import { useState, type FormEvent } from 'react'
import { ApiError, call, type Status, type Task } from './api'
import { useErrorText, useText } from './language'
import { VideoPicker, videoPath, type Picked } from './VideoPicker'

export function Register({ status }: { status: Status | null }) {
  const all = useText()
  const t = all.register
  const errorText = useErrorText()
  const [title, setTitle] = useState('')
  const [rule, setRule] = useState('')
  const [manual, setManual] = useState('')
  const [picked, setPicked] = useState<Picked | null>(null)
  const [consent, setConsent] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const submit = async (event: FormEvent) => {
    event.preventDefault()
    if (!picked) return
    setBusy(true)
    setError('')
    let created: Task | null = null
    try {
      const body = { title, success_rule: rule, manual, consent }
      created = await call<Task>('POST', '/tasks', body)
      await call<Task>('PUT', videoPath(created.id, picked), picked.file)
      await call<Task>('POST', `/tasks/${created.id}/analyze`)
      location.hash = `#/task/${created.id}`
    } catch (problem) {
      // The form keeps everything, so the unfinished task is not needed.
      if (created) await call('DELETE', `/tasks/${created.id}`).catch(() => {})
      setError(problem instanceof ApiError ? problem.message : 'other')
      setBusy(false)
    }
  }

  return (
      <form onSubmit={(event) => void submit(event)}>
        <div className="field">
          <label htmlFor="title">{t.title}</label>
          <input id="title" required maxLength={120} value={title} onChange={(e) => setTitle(e.target.value)} />
        </div>
        <div className="field">
          <label htmlFor="rule">{t.rule}</label>
          <p className="small" id="rule-help">
            {t.ruleHelp}
          </p>
          <input
            id="rule"
            required
            maxLength={500}
            aria-describedby="rule-help"
            value={rule}
            onChange={(e) => setRule(e.target.value)}
          />
        </div>
        <div className="field">
          <label htmlFor="manual">{t.manual}</label>
          <p className="small" id="manual-help">
            {t.manualHelp}
          </p>
          <textarea
            id="manual"
            required
            rows={8}
            maxLength={20000}
            aria-describedby="manual-help"
            value={manual}
            onChange={(e) => setManual(e.target.value)}
          />
        </div>
        <VideoPicker onPick={setPicked} />
        <div className="notice">
          <p>{status && !status.api_key_set ? t.consentMock : t.consentText}</p>
          {status && <p>{t.limits(status.max_upload_mb, status.task_days)}</p>}
          <label className="check">
            <input type="checkbox" required checked={consent} onChange={(e) => setConsent(e.target.checked)} />
            <span>{t.consent}</span>
          </label>
        </div>
        {error && <p role="alert">{errorText(error)}</p>}
        <button className="main" disabled={busy}>
          {busy ? t.sending : t.submit}
        </button>
        {busy && <p role="status">{t.wait}</p>}
      </form>
  )
}
