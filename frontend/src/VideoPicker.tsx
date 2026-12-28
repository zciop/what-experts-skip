import { useEffect, useRef, useState } from 'react'
import { useText } from './language'

export const LIMIT_S = 120
export type Picked = { file: File; start: number; length: number | null }

/** Choose a file, look at it, and choose two minutes of it when it is longer. */
export function VideoPicker({ onPick }: { onPick: (picked: Picked | null) => void }) {
  const t = useText().video
  const player = useRef<HTMLVideoElement>(null)
  const [file, setFile] = useState<File | null>(null)
  const [url, setUrl] = useState('')
  const [duration, setDuration] = useState<number | null>(null)
  const [noPreview, setNoPreview] = useState(false)
  const [start, setStart] = useState(0)

  useEffect(() => () => URL.revokeObjectURL(url), [url])

  const report = (next: File | null, from: number, seconds: number | null) =>
    onPick(next && { file: next, start: from, length: seconds && seconds > LIMIT_S ? LIMIT_S : null })

  const choose = (next: File | null) => {
    setFile(next)
    setUrl(next ? URL.createObjectURL(next) : '')
    setDuration(null)
    setNoPreview(false)
    setStart(0)
    report(next, 0, null)
  }
  const move = (value: number) => {
    const last = Math.max(0, (duration ?? 0) - 1)
    const next = Math.min(last, Math.max(0, Number.isFinite(value) ? value : 0))
    setStart(next)
    report(file, next, duration)
  }

  return (
    <div className="field">
      <label htmlFor="video">{t.label}</label>
      <p className="small" id="video-help">
        {t.help}
      </p>
      <input
        id="video"
        type="file"
        accept="video/mp4,.mp4"
        required
        aria-describedby="video-help"
        onChange={(event) => choose(event.target.files?.[0] ?? null)}
      />
      {url && !noPreview && (
        <video
          ref={player}
          src={url}
          controls
          muted
          playsInline
          aria-label={t.preview}
          onLoadedMetadata={(event) => {
            const seconds = event.currentTarget.duration
            setDuration(seconds)
            report(file, 0, seconds)
          }}
          onError={() => setNoPreview(true)}
        />
      )}
      {noPreview && <p>{t.noPreview}</p>}
      {duration !== null && duration > LIMIT_S && (
        <div className="notice">
          <p>{t.tooLong}</p>
          <div className="row">
            <label htmlFor="start">{t.start}</label>
            <input
              id="start"
              type="number"
              min={0}
              max={Math.floor(duration - 1)}
              step="any"
              value={start}
              onChange={(event) => move(event.target.valueAsNumber)}
            />
            <button type="button" onClick={() => move(Math.floor(player.current?.currentTime ?? 0))}>
              {t.useCurrent}
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

export function videoPath(taskId: string, { start, length }: Picked): string {
  return `/tasks/${taskId}/video` + (length === null ? '' : `?start_s=${start}&length_s=${length}`)
}
