import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { errorMessage, put, request } from './api'
import { setDisplayLanguage } from './i18n'
import type { Settings, SettingsChange } from './types'

// The service's settings (SP-GEVANNI-139, 140), read when the WebUI opens and each time Settings opens, and shared by
// the screens. The screens show the saved display language from the moment it is read or saved; a service that cannot
// return its settings leaves them in English. A save fails with the service's error for the field that sent it.
type SettingsState = {
  settings: Settings | null
  error: string
  reload: () => void
  save: (change: SettingsChange) => Promise<void>
}
const SettingsContext = createContext<SettingsState | null>(null)

export function SettingsProvider({ children }: { children: ReactNode }) {
  const [settings, setSettings] = useState<Settings | null>(null)
  const [error, setError] = useState('')
  const mounted = useRef(true)
  const reading = useRef(false)
  // Each read and save takes a ticket; only the answer to the latest one is kept, so an earlier read that answers
  // after a save cannot put back what the save replaced.
  const latest = useRef(0)

  const reload = useCallback(() => {
    if (reading.current) return
    reading.current = true
    const ticket = ++latest.current
    setError('')
    void request<Settings>('/api/settings')
      .then(result => {
        if (!mounted.current || ticket !== latest.current) return
        setSettings(result)
        void setDisplayLanguage(result.language)
      })
      .catch(cause => { if (mounted.current && ticket === latest.current) setError(errorMessage(cause)) })
      .finally(() => { reading.current = false })
  }, [])

  const save = useCallback(async (change: SettingsChange) => {
    const ticket = ++latest.current
    const result = await put<Settings>('/api/settings', change)
    if (!mounted.current || ticket !== latest.current) return
    setSettings(result)
    if ('language' in change) await setDisplayLanguage(result.language)
  }, [])

  useEffect(() => {
    mounted.current = true
    reload()
    return () => { mounted.current = false }
  }, [reload])

  return <SettingsContext.Provider value={{ settings, error, reload, save }}>{children}</SettingsContext.Provider>
}

export function useSettings() {
  const state = useContext(SettingsContext)
  if (!state) throw new Error('useSettings needs a SettingsProvider')
  return state
}
