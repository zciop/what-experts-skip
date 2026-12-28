import { useEffect, useRef, useState, type SyntheticEvent } from 'react'
import type { Range } from './api'
import { useText } from './language'

const AROUND_MS = 3000

/** Plays only the chosen part, and can show what happens just before and after it. */
export function Clip({ src, range }: { src: string; range: Range }) {
  const t = useText()
  const video = useRef<HTMLVideoElement>(null)
  const stopAt = useRef<number | null>(null)
  const [broken, setBroken] = useState(false)
  // A moment without length would stop before anything is visible.
  const [start, end] = [range[0], Math.max(range[1], range[0] + 500)]

  const play = (from: number, to: number) => {
    const player = video.current
    if (!player) return
    player.currentTime = Math.max(0, from) / 1000
    stopAt.current = to / 1000
    void player.play().catch(() => {})
  }

  useEffect(() => {
    let frame = 0
    // timeupdate fires only a few times a second, which is too coarse for a short action.
    const watch = () => {
      const player = video.current
      if (player && stopAt.current !== null && player.currentTime >= stopAt.current) {
        player.pause()
        stopAt.current = null
      }
      frame = requestAnimationFrame(watch)
    }
    frame = requestAnimationFrame(watch)
    return () => cancelAnimationFrame(frame)
  }, [])

  useEffect(() => {
    stopAt.current = null
    const player = video.current
    if (player) {
      player.pause()
      player.currentTime = start / 1000
    }
  }, [src, start])

  const showStart = (event: SyntheticEvent<HTMLVideoElement>) => {
    event.currentTarget.currentTime = start / 1000
  }

  return (
    <div className="clip">
      <video
        ref={video}
        src={src}
        muted
        playsInline
        controls
        preload="auto"
        aria-label={t.clip.label}
        onLoadedMetadata={showStart}
        onError={() => setBroken(true)}
      />
      {broken && <p role="alert">{t.clip.broken}</p>}
      <div className="row">
        <button onClick={() => play(start - AROUND_MS, start)} disabled={start === 0}>
          {t.clip.before}
        </button>
        <button className="main" onClick={() => play(start, end)}>
          {t.clip.play}
        </button>
        <button onClick={() => play(end, end + AROUND_MS)}>{t.clip.after}</button>
      </div>
      <p className="small">
        {(start / 1000).toFixed(1)}–{(end / 1000).toFixed(1)} {t.clip.seconds}
      </p>
    </div>
  )
}
