import { useCallback, useEffect, useState } from 'react'
import { text, type Language } from './text'

type Status = { database: boolean; ffmpeg: boolean; api_key_set: boolean }

export default function App() {
  const [language, setLanguage] = useState<Language>('en')
  const [status, setStatus] = useState<Status | 'loading' | 'offline'>('loading')
  const t = text[language]

  const check = useCallback(async () => {
    setStatus('loading')
    try {
      const response = await fetch('/api/status')
      if (!response.ok) throw new Error(`HTTP ${response.status}`)
      setStatus((await response.json()) as Status)
    } catch {
      setStatus('offline')
    }
  }, [])

  useEffect(() => void check(), [check])
  useEffect(() => {
    document.documentElement.lang = language
  }, [language])

  return (
    <main>
      <header>
        <h1>What Experts Skip</h1>
        <div role="group" aria-label="Language / 언어">
          <button lang="en" aria-pressed={language === 'en'} onClick={() => setLanguage('en')}>
            English
          </button>
          <button lang="ko" aria-pressed={language === 'ko'} onClick={() => setLanguage('ko')}>
            한국어
          </button>
        </div>
      </header>
      <p className="tagline">{t.tagline}</p>
      <p>{t.notReady}</p>

      <h2>{t.status}</h2>
      <div aria-live="polite">
        {status === 'loading' && <p>{t.loading}</p>}
        {status === 'offline' && (
          <>
            <p>{t.offline}</p>
            <button onClick={() => void check()}>{t.retry}</button>
          </>
        )}
        {typeof status === 'object' && (
          <dl>
            <div>
              <dt>{t.database}</dt>
              <dd>{status.database ? t.ok : t.failed}</dd>
            </div>
            <div>
              <dt>{t.ffmpeg}</dt>
              <dd>{status.ffmpeg ? t.ok : t.failed}</dd>
            </div>
            <div>
              <dt>{t.key}</dt>
              <dd>{status.api_key_set ? t.keySet : t.keyMissing}</dd>
            </div>
            <div>
              <dt>{t.results}</dt>
              <dd>{t.notMeasured}</dd>
            </div>
          </dl>
        )}
      </div>
    </main>
  )
}
