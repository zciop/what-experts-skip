import { useEffect, useState } from 'react'
import { ApiError, call } from './api'
import { useErrorText, useText } from './language'
import { Material, type GuideStep } from './Material'

type View = {
  title: string
  success_rule: string
  mock: boolean
  steps: GuideStep[]
  version: number
  has_video: boolean
}

export function Guide({ id }: { id: string }) {
  const t = useText().guide
  const errorText = useErrorText()
  const [guide, setGuide] = useState<View | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    call<View>('GET', `/guides/${id}`)
      .then(setGuide)
      .catch((problem) => setError(problem instanceof ApiError ? problem.message : 'other'))
  }, [id])

  if (error) return <p role="alert">{errorText(error)}</p>
  if (!guide) return <p role="status">{t.loading}</p>
  const base = `/api/guides/${id}`
  return (
    <div className="reading">
      <h1>{guide.title}</h1>
      <p>{t.rule(guide.success_rule)}</p>
      {guide.mock && <p className="mock">{t.mock}</p>}
      <Material
        steps={guide.steps}
        source={guide.has_video ? { video: `${base}/video`, still: (ms) => `${base}/still/${ms}` } : null}
      />
      <p className="small">{t.version(guide.version)}</p>
      <button className="no-print" onClick={() => print()}>
        {t.print}
      </button>
    </div>
  )
}
