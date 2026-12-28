import { useEffect, useRef, useState } from 'react'
import type { Range } from './api'
import { useText } from './language'

export type Part = {
  origin: 'original' | 'added' | 'replaced'
  text: string
  reason: string
  condition: string
  omission_result: string
  clip_ms: Range | null
}
export type GuideStep = { step_id: string; parts: Part[] }
type Source = { video: string; still: (ms: number) => string }

/** The steps as a reader sees them: action, scene, reason. Nothing is added to unchanged lines. */
export function Material({ steps, source }: { steps: GuideStep[]; source: Source | null }) {
  const t = useText().guide
  return (
    <ol className="steps">
      {steps.map((step) => (
        <li key={step.step_id}>
          {step.parts.map((part, n) => (
            <div key={n} className="part">
              <p className="action">
                {part.condition && <strong>{t.when(part.condition)} </strong>}
                {part.text}
              </p>
              {part.clip_ms && source && <Scene range={part.clip_ms} source={source} name={part.text} />}
              {part.reason && (
                <p>
                  <strong>{t.why}</strong> {part.reason}
                </p>
              )}
              {part.omission_result && (
                <p>
                  <strong>{t.tried}</strong> {part.omission_result}
                </p>
              )}
            </div>
          ))}
        </li>
      ))}
    </ol>
  )
}

/** A still picture that plays its short scene again and again after a tap. */
function Scene({ range, source, name }: { range: Range; source: Source; name: string }) {
  const t = useText().guide
  const video = useRef<HTMLVideoElement>(null)
  const [playing, setPlaying] = useState(false)
  const [broken, setBroken] = useState(false)
  const start = range[0] / 1000
  const end = Math.max(range[1], range[0] + 500) / 1000

  useEffect(() => {
    if (!playing) return
    let frame = 0
    const watch = () => {
      const player = video.current
      if (player && (player.currentTime >= end || player.ended)) {
        player.currentTime = start
        void player.play().catch(() => {})
      }
      frame = requestAnimationFrame(watch)
    }
    frame = requestAnimationFrame(watch)
    return () => cancelAnimationFrame(frame)
  }, [playing, start, end])

  const still = source.still(Math.floor((range[0] + range[1]) / 2))
  return (
    <div className="scene">
      <img src={still} alt={t.picture(name)} className={playing ? 'print-only' : undefined} />
      {playing && (
        <video
          ref={video}
          src={source.video}
          poster={still}
          muted
          playsInline
          autoPlay
          aria-label={t.picture(name)}
          onLoadedMetadata={(event) => {
            event.currentTarget.currentTime = start
          }}
          onError={() => {
            setPlaying(false)
            setBroken(true)
          }}
        />
      )}
      <button onClick={() => setPlaying(!playing)} aria-label={`${playing ? t.stop : t.play}: ${name}`}>
        {playing ? t.stop : t.play}
      </button>
      {broken && <p role="alert">{t.broken}</p>}
    </div>
  )
}
