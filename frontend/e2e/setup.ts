import { execFileSync } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { resolve } from 'node:path'

export const VIDEO = resolve('../data/e2e/sample.mp4')

/** Makes a ten-second test picture, so no real footage is needed. */
export default function setup() {
  mkdirSync(resolve('../data/e2e'), { recursive: true })
  const find = 'from app.ffmpeg import find_ffmpeg; print(find_ffmpeg())'
  const python = ['run', '--locked', 'python', '-c', find]
  const ffmpeg = execFileSync('uv', python, { cwd: '../backend', encoding: 'utf8' }).trim()
  const source = 'testsrc=size=640x360:rate=10:duration=10'
  execFileSync(ffmpeg, ['-v', 'error', '-y', '-f', 'lavfi', '-i', source, '-pix_fmt', 'yuv420p', VIDEO])
}
