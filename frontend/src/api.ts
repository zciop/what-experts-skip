export type Range = [number, number]
export type Kind = 'required' | 'conditional' | 'habit' | 'unsure'
export type Decision = { kind: Kind; reason: string; condition: string; omission_result: string }
export type Change = {
  new_text: string
  position: 'before' | 'after'
  approval: 'pending' | 'approved' | 'rejected'
}
export type Item = {
  candidate: {
    candidate_id: string
    step_id: string
    kind: 'missing' | 'conflict'
    question: string
    instruction: string
  }
  clip_ms: Range | null
  seen: string | null
  before: string
  after: string
  decision: Decision | null
  change: Change | null
}
export type Task = {
  id: string
  title: string
  success_rule: string
  steps: { step_id: string; text: string }[]
  state: 'needs_video' | 'ready' | 'running' | 'done' | 'failed'
  error: string | null
  duration_s: number | null
  outcome: 'ok' | 'no_candidate' | 'not_visible' | null
  mock: boolean
  example: boolean
  model: string | null
  answered_at: string | null
  items: Item[]
  guide_id: string
  guide_version: number | null
  guide_outdated: boolean
}

export type Status = { api_key_set: boolean; max_upload_mb: number; task_days: number }

/** The message is a short code from the server, or "offline". */
export class ApiError extends Error {}

export async function call<T>(
  method: string,
  path: string,
  body?: unknown,
  extra: Record<string, string> = {},
): Promise<T> {
  const file = body instanceof Blob
  let response: Response
  try {
    response = await fetch(`/api${path}`, {
      method,
      headers: body === undefined || file ? extra : { 'Content-Type': 'application/json', ...extra },
      body: body === undefined ? undefined : file ? body : JSON.stringify(body),
    })
  } catch {
    throw new ApiError('offline')
  }
  if (response.ok) return (response.status === 204 ? undefined : await response.json()) as T
  const answer = (await response.json().catch(() => ({}))) as { detail?: unknown }
  if (typeof answer.detail === 'string') throw new ApiError(answer.detail)
  throw new ApiError(response.status === 422 ? 'invalid' : response.status >= 500 ? 'offline' : 'other')
}
