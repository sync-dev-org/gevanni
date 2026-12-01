import { useCallback, useEffect, useRef, useState } from 'react'
import { errorMessage, post, request } from './api'
import type { Trial } from './types'

export function useTrials() {
  const [trials, setTrials] = useState<Trial[]>([])
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState<string[]>([])
  const activeRead = useRef<AbortController | null>(null)

  const reload = useCallback(async (clearError = true) => {
    if (activeRead.current?.signal.aborted) return
    activeRead.current?.abort()
    const controller = new AbortController()
    activeRead.current = controller
    const { signal } = controller
    setLoading(true)
    if (clearError) setError('')
    try {
      const history = await request<{ jobs: Trial[] }>('/api/jobs', { signal })
      if (signal.aborted) return
      const details = await Promise.all(history.jobs.map(summary => request<Trial>(`/api/jobs/${summary.id}`, { signal })))
      if (!signal.aborted) setTrials(details)
    } catch (error) { if (!signal.aborted) setError(errorMessage(error)) }
    finally { if (!signal.aborted) setLoading(false) }
  }, [])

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

  async function action(id: string, operation: 'cancel' | 'fetch' | 'retry' | 'delete') {
    if (busy.includes(id) || activeRead.current?.signal.aborted) return
    setBusy(previous => [...previous, id])
    setError('')
    try {
      if (operation === 'delete') {
        await request<void>(`/api/jobs/${id}`, { method: 'DELETE' })
      } else {
        await post(`/api/jobs/${id}/${operation}`)
      }
      await reload(false)
    } catch (error) {
      if (!activeRead.current?.signal.aborted) setError(errorMessage(error))
    } finally {
      if (!activeRead.current?.signal.aborted) setBusy(previous => previous.filter(item => item !== id))
    }
  }

  return { trials, loading, error, busy, reload, action }
}
