import { useCallback, useEffect, useRef, useState } from 'react'
import { ApiError, errorMessage, post, request } from './api'
import type { Trial } from './types'

// Which jobs a screen shows: every job, the jobs of one provider and model (SP-GEVANNI-130), or one job.
export type HistoryScope = { provider: string; model: string } | { job: string } | 'all'
export type Operation = 'cancel' | 'fetch' | 'retry' | 'delete'
// A job the service would not delete, and the reason it gave.
export type Refusal = { id: string; message: string }

function listUrl(scope: HistoryScope) {
  if (scope === 'all' || 'job' in scope) return '/api/jobs'
  return `/api/jobs?${new URLSearchParams({ provider: scope.provider, model: scope.model })}`
}

export function useTrials(scope: HistoryScope) {
  const [trials, setTrials] = useState<Trial[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [missing, setMissing] = useState(false)
  const [busy, setBusy] = useState<string[]>([])
  const activeRead = useRef<AbortController | null>(null)
  const job = typeof scope === 'object' && 'job' in scope ? scope.job : null
  const list = listUrl(scope)

  const reload = useCallback(async (clearError = true) => {
    if (activeRead.current?.signal.aborted) return
    activeRead.current?.abort()
    const controller = new AbortController()
    activeRead.current = controller
    const { signal } = controller
    setLoading(true)
    if (clearError) setError('')
    try {
      if (job !== null) {
        const detail = await request<Trial>(`/api/jobs/${encodeURIComponent(job)}`, { signal })
        if (!signal.aborted) { setTrials([detail]); setMissing(false) }
      } else {
        // Each item of the job list holds the job's sent settings, tasks and artifacts, as the job's own record does, so
        // the history is built from the list alone.
        const history = await request<{ jobs: Trial[] }>(list, { signal })
        if (!signal.aborted) setTrials(history.jobs)
      }
    } catch (error) {
      if (signal.aborted) return
      if (job !== null && error instanceof ApiError && error.status === 404) { setTrials([]); setMissing(true) }
      else setError(errorMessage(error))
    }
    finally { if (!signal.aborted) setLoading(false) }
  }, [job, list])

  useEffect(() => {
    // A StrictMode effect replay starts a fresh lifetime after the previous cleanup.
    activeRead.current = null
    void reload()
    return () => activeRead.current?.abort()
  }, [reload])

  useEffect(() => {
    if (loading || !trials.some(trial => trial.status === 'running')) return
    let stopped = false
    let timer: ReturnType<typeof setTimeout>
    const schedule = () => {
      timer = setTimeout(async () => {
        await reload(false)
        if (!stopped) schedule()
      }, 1500)
    }
    schedule()
    return () => { stopped = true; clearTimeout(timer) }
  }, [trials, loading, reload])

  // Resolves true when the service accepted the operation.
  async function action(id: string, operation: Operation) {
    if (busy.includes(id) || activeRead.current?.signal.aborted) return false
    setBusy(previous => [...previous, id])
    setError('')
    try {
      if (operation === 'delete') {
        await request<void>(`/api/jobs/${id}`, { method: 'DELETE' })
      } else {
        await post(`/api/jobs/${id}/${operation}`)
      }
      // A screen that shows only the deleted job leaves it instead of reading it again.
      if (operation === 'delete' && job !== null) setTrials([])
      else await reload(false)
      return true
    } catch (error) {
      if (!activeRead.current?.signal.aborted) setError(errorMessage(error))
      return false
    } finally {
      if (!activeRead.current?.signal.aborted) setBusy(previous => previous.filter(item => item !== id))
    }
  }

  // Deletes each chosen job with its own request (SP-GEVANNI-159) and resolves the jobs the service refused, with its
  // reasons. The removed jobs leave the history at once; the list is then read again.
  async function removeMany(ids: string[]): Promise<Refusal[]> {
    const pending = ids.filter(id => !busy.includes(id))
    if (pending.length === 0 || activeRead.current?.signal.aborted) return []
    setBusy(previous => [...previous, ...pending])
    setError('')
    const results = await Promise.allSettled(pending.map(id => request<void>(`/api/jobs/${encodeURIComponent(id)}`, { method: 'DELETE' })))
    const refused = results.flatMap((result, index) => result.status === 'rejected' ? [{ id: pending[index], message: errorMessage(result.reason) }] : [])
    const removed = pending.filter((_, index) => results[index].status === 'fulfilled')
    if (activeRead.current?.signal.aborted) return refused
    setTrials(previous => previous.filter(trial => !removed.includes(trial.id)))
    setBusy(previous => previous.filter(item => !pending.includes(item)))
    await reload(false)
    return refused
  }

  return { trials, loading, error, missing, busy, reload, action, removeMany }
}
