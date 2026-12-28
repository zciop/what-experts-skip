import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { ApiError, call } from './api'
import { useErrorText, useText } from './language'
import { Material, type GuideStep } from './Material'

type Outcome = 'done' | 'gave_up' | 'timeout'
type PhotoName = 'top' | 'angle'
type View = {
  title: string
  success_rule: string
  limit_s: number
  delete_by: string
  rehearsal: boolean
  state: 'new' | 'running' | 'finished' | 'in_use' | 'over'
  elapsed_s: number | null
  outcome: Outcome | 'withdrawn' | null
  answered: boolean
  photos: PhotoName[]
  retake: boolean
  steps: GuideStep[] | null
  full_video: boolean
  mock: boolean
}
type Report = { outcome: Outcome; elapsed_s: number }
type Saved = { session: string; report?: Report }

function newSession(): string {
  // randomUUID needs https, and a phone on the same wifi may open the page without it.
  return [...crypto.getRandomValues(new Uint8Array(24))].map((b) => b.toString(16).padStart(2, '0')).join('')
}

function load(key: string): Saved {
  try {
    const saved = JSON.parse(localStorage.getItem(key) ?? '') as Saved
    if (saved.session) return saved
  } catch {
    // Nothing saved yet.
  }
  const fresh = { session: newSession() }
  localStorage.setItem(key, JSON.stringify(fresh))
  return fresh
}

export function Trial({ code }: { code: string }) {
  const t = useText().trial
  const errorText = useErrorText()
  const key = `trial:${code}`
  const [saved, setSaved] = useState(() => load(key))
  const [view, setView] = useState<View | null>(null)
  const [error, setError] = useState('')
  const [withdrawn, setWithdrawn] = useState(false)
  // Time on the server when the view arrived, plus the time since then on this device.
  const arrived = useRef({ elapsed: 0, at: 0 })

  const show = useCallback((next: View) => {
    arrived.current = { elapsed: next.elapsed_s ?? 0, at: performance.now() }
    setView(next)
    setError('')
  }, [])
  const fail = (problem: unknown) => setError(problem instanceof ApiError ? problem.message : 'other')
  const headers = { 'X-Session': saved.session }

  const refresh = useCallback(() => {
    call<View>('GET', `/trials/${code}`, undefined, { 'X-Session': saved.session }).then(show).catch(fail)
  }, [code, saved.session, show])
  useEffect(refresh, [refresh])

  const elapsed = () => arrived.current.elapsed + (performance.now() - arrived.current.at) / 1000

  // The time is kept on this device first, then sent until the server has it.
  const report = useCallback(
    (next: Report) => {
      const all = { session: saved.session, report: next }
      localStorage.setItem(key, JSON.stringify(all))
      setSaved(all)
    },
    [key, saved.session],
  )
  const waiting = saved.report
  const running = view?.state === 'running'
  useEffect(() => {
    if (!waiting || !running) return
    let stopped = false
    const send = () =>
      call<View>('POST', `/trials/${code}/finish`, { session: saved.session, ...waiting })
        .then((next) => {
          if (!stopped) show(next)
        })
        .catch((problem) => {
          if (!stopped) fail(problem)
        })
    void send()
    const timer = setInterval(() => void send(), 3000)
    return () => {
      stopped = true
      clearInterval(timer)
    }
  }, [waiting, running, code, saved.session, show])

  const limit = view?.limit_s ?? 0
  useEffect(() => {
    if (!running || waiting) return
    const left = (limit - elapsed()) * 1000
    const timer = setTimeout(() => report({ outcome: 'timeout', elapsed_s: limit }), Math.max(0, left))
    return () => clearTimeout(timer)
  }, [running, waiting, limit, report, view])

  const withdraw = async () => {
    if (!confirm(t.withdrawConfirm)) return
    try {
      await call('DELETE', `/trials/${code}`, undefined, headers)
      localStorage.removeItem(key)
      setWithdrawn(true)
    } catch (problem) {
      fail(problem)
    }
  }

  if (withdrawn) return <p role="status">{t.withdrawn}</p>
  if (!view) {
    return error ? (
      <>
        <p role="alert">{errorText(error)}</p>
        <button onClick={refresh}>{t.retry}</button>
      </>
    ) : (
      <p role="status">{t.loading}</p>
    )
  }
  const base = `/api/trials/${code}`
  const query = `?session=${saved.session}`

  return (
    <div className="reading">
      <h1>{view.title}</h1>
      {view.rehearsal && <p className="mock">{t.rehearsal}</p>}
      {view.state === 'in_use' && <p className="notice">{t.inUse}</p>}
      {view.state === 'over' && <p className="notice">{t.over}</p>}
      {view.state === 'new' && (
        <Start
          view={view}
          onStart={async (experience) => {
            const device = matchMedia('(max-width: 48rem)').matches ? 'phone' : 'computer'
            const body = { session: saved.session, consent: true, first_time: true, experience, device }
            try {
              show(await call<View>('POST', `/trials/${code}/start`, body))
              scrollTo(0, 0)
            } catch (problem) {
              fail(problem)
            }
          }}
        />
      )}
      {running && !waiting && view.steps && (
        <>
          <p>{t.rule(view.success_rule)}</p>
          <p>{t.limit(view.limit_s / 60)}</p>
          {view.mock && <p className="mock">{t.mock}</p>}
          <Material
            steps={view.steps}
            source={{ video: `${base}/video${query}`, still: (ms) => `${base}/still/${ms}${query}` }}
          />
          {view.full_video && (
            <video src={`${base}/video${query}`} controls muted playsInline aria-label={t.fullVideo} />
          )}
          <div className="finish">
            <button
              className="main"
              onClick={() => {
                // Taken before the question, so reading it costs no time.
                const seconds = elapsed()
                if (confirm(t.doneConfirm)) report({ outcome: 'done', elapsed_s: seconds })
              }}
            >
              {t.done}
            </button>
            <button
              onClick={() => {
                const seconds = elapsed()
                if (confirm(t.stopConfirm)) report({ outcome: 'gave_up', elapsed_s: seconds })
              }}
            >
              {t.stop}
            </button>
          </div>
        </>
      )}
      {running && waiting && (
        <p role="status" className="notice">
          {t.saving}
        </p>
      )}
      {view.state === 'finished' && <After view={view} code={code} headers={headers} onView={show} />}
      {error && <p role="alert">{errorText(error)}</p>}
      {(running || view.state === 'finished') && (
        <details className="end">
          <summary>{t.withdraw}</summary>
          <p>{t.withdrawText}</p>
          <button onClick={() => void withdraw()}>{t.withdraw}</button>
        </details>
      )}
    </div>
  )
}

function Start({ view, onStart }: { view: View; onStart: (experience: string) => Promise<void> }) {
  const t = useText().trial
  const [experience, setExperience] = useState('')
  const [busy, setBusy] = useState(false)
  return (
    <form
      onSubmit={(event) => {
        event.preventDefault()
        setBusy(true)
        void onStart(experience).finally(() => setBusy(false))
      }}
    >
      <h2>{t.before}</h2>
      <ul>
        {t.prepare.map((line) => (
          <li key={line}>{line}</li>
        ))}
        <li>{t.limit(view.limit_s / 60)}</li>
      </ul>
      <h2>{t.recorded}</h2>
      <p>{t.recordedText(view.delete_by)}</p>
      <fieldset>
        <legend>{t.experience}</legend>
        {(['little', 'often'] as const).map((value) => (
          <label className="check" key={value}>
            <input
              type="radio"
              name="experience"
              required
              checked={experience === value}
              onChange={() => setExperience(value)}
            />
            <span>{t.levels[value]}</span>
          </label>
        ))}
      </fieldset>
      <label className="check">
        <input type="checkbox" required />
        <span>{t.firstTime}</span>
      </label>
      <label className="check">
        <input type="checkbox" required />
        <span>{t.consent}</span>
      </label>
      <p>{t.startText}</p>
      <button className="main" disabled={busy}>
        {t.start}
      </button>
    </form>
  )
}

/** Drawing the photo again turns it upright and drops its location before it leaves the phone. */
async function cleanPhoto(file: File): Promise<Blob> {
  const picture = await createImageBitmap(file)
  const scale = Math.min(1, 1600 / Math.max(picture.width, picture.height))
  const canvas = document.createElement('canvas')
  canvas.width = Math.round(picture.width * scale)
  canvas.height = Math.round(picture.height * scale)
  canvas.getContext('2d')!.drawImage(picture, 0, 0, canvas.width, canvas.height)
  return new Promise((resolve, reject) =>
    canvas.toBlob((blob) => (blob ? resolve(blob) : reject(new Error())), 'image/jpeg', 0.85),
  )
}

const YES_NO = ['help', 'late_mistake', 'device_problem'] as const
const COUNTS = ['refolds', 'questions'] as const

function After(props: {
  view: View
  code: string
  headers: Record<string, string>
  onView: (view: View) => void
}) {
  const { view, code, headers, onView } = props
  const t = useText().trial
  const errorText = useErrorText()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const needsPhotos = view.outcome === 'done'

  const work = async (send: () => Promise<View>) => {
    setBusy(true)
    setError('')
    try {
      onView(await send())
    } catch (problem) {
      setError(problem instanceof ApiError ? problem.message : 'photo_unreadable')
    }
    setBusy(false)
  }
  const answer = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    const form = new FormData(event.currentTarget)
    const body = {
      ...Object.fromEntries(YES_NO.map((name) => [name, form.get(name) === 'yes'])),
      ...Object.fromEntries(COUNTS.map((name) => [name, Number(form.get(name))])),
    }
    void work(() => call<View>('PUT', `/trials/${code}/answers`, body, headers))
  }

  return (
    <>
      <p role="status" className="notice">
        {view.outcome === 'timeout' ? t.timeout : view.outcome === 'gave_up' ? t.gaveUp : t.saved}
      </p>
      {needsPhotos && (
        <section>
          <h2>{t.photos}</h2>
          <p>{t.photosText}</p>
          {view.retake && <p className="notice">{t.retake}</p>}
          {(['top', 'angle'] as const).map((name) => (
            <div className="field" key={name}>
              <label htmlFor={name}>
                {t.photo[name]} — {view.photos.includes(name) ? t.sent : t.notSent}
              </label>
              <input
                id={name}
                type="file"
                accept="image/jpeg,image/png"
                disabled={busy}
                onChange={(event) => {
                  const file = event.target.files?.[0]
                  if (!file) return
                  void work(async () =>
                    call<View>('PUT', `/trials/${code}/photos/${name}`, await cleanPhoto(file), headers),
                  )
                }}
              />
            </div>
          ))}
        </section>
      )}
      {!view.answered && (
        <form onSubmit={answer}>
          <h2>{t.questions}</h2>
          {YES_NO.map((name) => (
            <fieldset key={name}>
              <legend>{t.ask[name]}</legend>
              <div className="row">
                {(['yes', 'no'] as const).map((value) => (
                  <label className="check" key={value}>
                    <input type="radio" name={name} value={value} required />
                    <span>{t[value]}</span>
                  </label>
                ))}
              </div>
            </fieldset>
          ))}
          {COUNTS.map((name) => (
            <div className="field" key={name}>
              <label htmlFor={name}>{t.ask[name]}</label>
              <input id={name} name={name} type="number" min={0} max={999} step={1} required />
            </div>
          ))}
          <button className="main" disabled={busy}>
            {t.send}
          </button>
        </form>
      )}
      {error && <p role="alert">{errorText(error)}</p>}
      {view.answered && (!needsPhotos || (view.photos.length === 2 && !view.retake)) && (
        <p role="status">{t.thanks}</p>
      )}
    </>
  )
}
