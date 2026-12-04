import { useEffect, useState } from 'react'
import { errorMessage, request } from './api'
import type { Trial } from './types'

// How much each model was used, counted by the WebUI from the REST API's job history (SP-GEVANNI-135): the number of
// its jobs, and its last use, the latest time the service accepted one of them.
export type ModelUsage = { provider: string; model: string; jobs: number; lastUsed: string | null }
type Listed = Pick<Trial, 'provider' | 'model' | 'job' | 'accepted_at'>

export const usageKey = (provider: string, model: string) => `${provider}\n${model}`

export function countUsage(jobs: Listed[]) {
  const usage = new Map<string, ModelUsage>()
  for (const item of jobs) {
    const model = item.job?.app_id ?? item.model
    if (!model) continue
    const key = usageKey(item.provider, model)
    const entry = usage.get(key) ?? { provider: item.provider, model, jobs: 0, lastUsed: null }
    entry.jobs += 1
    if (item.accepted_at && (entry.lastUsed === null || Date.parse(item.accepted_at) > Date.parse(entry.lastUsed))) entry.lastUsed = item.accepted_at
    usage.set(key, entry)
  }
  return usage
}

// Latest use first. Models without a use keep their order after the used ones, as Array.sort is stable.
export function byLatestUse(a?: ModelUsage, b?: ModelUsage) {
  const at = (entry?: ModelUsage) => entry?.lastUsed ? Date.parse(entry.lastUsed) : null
  const [first, second] = [at(a), at(b)]
  if (first === second) return 0
  if (first === null) return 1
  if (second === null) return -1
  return second - first
}

// The usage of every model in the job history, read once when a screen opens. Null until the history arrives.
export function useModelUsage() {
  const [usage, setUsage] = useState<Map<string, ModelUsage> | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    void request<{ jobs: Listed[] }>('/api/jobs', { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) setUsage(countUsage(result.jobs)) })
      .catch(cause => { if (!controller.signal.aborted) setError(errorMessage(cause)) })
    return () => controller.abort()
  }, [])
  return { usage, error }
}
