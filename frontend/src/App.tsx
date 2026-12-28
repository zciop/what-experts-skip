import { useEffect, useState } from 'react'
import type { Status } from './api'
import { Author } from './Author'
import { Example } from './Example'
import { Grade } from './Grade'
import { Guide } from './Guide'
import { LanguageContext } from './language'
import { Register } from './Register'
import { Study } from './Study'
import { text, type Language } from './text'
import { Trial } from './Trial'

const SAVED = 'language'

function useRoute(): string[] {
  const [hash, setHash] = useState(location.hash)
  useEffect(() => {
    const change = () => {
      setHash(location.hash)
      scrollTo(0, 0)
    }
    addEventListener('hashchange', change)
    return () => removeEventListener('hashchange', change)
  }, [])
  return hash.replace(/^#\/?/, '').split('/')
}

export default function App() {
  const [language, setLanguage] = useState<Language>(() =>
    localStorage.getItem(SAVED) === 'ko' ? 'ko' : 'en',
  )
  const [status, setStatus] = useState<Status | null>(null)
  const [offline, setOffline] = useState(false)
  const [page, id] = useRoute()
  const t = text[language]

  useEffect(() => {
    document.documentElement.lang = language
    localStorage.setItem(SAVED, language)
  }, [language])

  useEffect(() => {
    fetch('/api/status')
      .then((response) => {
        if (!response.ok) throw new Error()
        return response.json() as Promise<Status>
      })
      .then((next) => {
        setStatus(next)
        setOffline(false)
      })
      .catch(() => setOffline(true))
  }, [page])

  return (
    <LanguageContext value={language}>
      <header>
        <a href="#/" className="brand">
          What Experts Skip
        </a>
        <div role="group" aria-label="Language / 언어" className="row">
          <button lang="en" aria-pressed={language === 'en'} onClick={() => setLanguage('en')}>
            English
          </button>
          <button lang="ko" aria-pressed={language === 'ko'} onClick={() => setLanguage('ko')}>
            한국어
          </button>
        </div>
      </header>
      <main>
        {offline && <p role="alert">{t.errors.offline}</p>}
        {page === 'task' && id ? (
          <Author key={id} id={id} />
        ) : page === 'guide' && id ? (
          <Guide key={id} id={id} />
        ) : page === 'trial' && id ? (
          <Trial key={id} code={id} />
        ) : page === 'study' && id ? (
          <Study key={id} id={id} />
        ) : page === 'grade' && id ? (
          <Grade key={id} id={id} />
        ) : (
          <>
            <h1>{t.register.tagline}</h1>
            <Example />
            <h2>{t.register.own}</h2>
            {status && !status.api_key_set && <p className="mock">{t.register.mock}</p>}
            <Register status={status} />
          </>
        )}
      </main>
    </LanguageContext>
  )
}
