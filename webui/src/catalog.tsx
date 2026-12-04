import { createContext, useCallback, useContext, useEffect, useRef, useState, type ReactNode } from 'react'
import { errorMessage, request } from './api'

// The providers and their models as the REST API lists them (SP-GEVANNI-64). Each list is read once per App and shared
// by the screens, so moving between the top page and model pages does not read them again.
type Catalog = {
  providers: string[] | null
  models: Record<string, string[] | undefined>
  error: string
  loadModels: (provider: string) => void
  // Whether the REST API reported that the service has no credentials for the provider (SP-GEVANNI-137, 138).
  lacksCredentials: (provider: string) => boolean
}
// `credentials` holds each provider's state; a service that does not report it, and any provider it leaves out, is
// taken to have credentials, so the screens keep sending its jobs.
type ProviderList = { providers: string[]; credentials?: Record<string, { configured?: boolean } | null> }
const lacking = (list: ProviderList) => Object.entries(list.credentials ?? {}).filter(([, state]) => state?.configured === false).map(([provider]) => provider)

const CatalogContext = createContext<Catalog | null>(null)

export function CatalogProvider({ children }: { children: ReactNode }) {
  const [providers, setProviders] = useState<string[] | null>(null)
  const [models, setModels] = useState<Record<string, string[] | undefined>>({})
  const [error, setError] = useState('')
  const [unset, setUnset] = useState<string[]>([])
  const requested = useRef(new Set<string>())
  const mounted = useRef(true)

  useEffect(() => {
    mounted.current = true
    const controller = new AbortController()
    void request<ProviderList>('/api/providers', { signal: controller.signal })
      .then(result => { if (!controller.signal.aborted) { setProviders(result.providers); setUnset(lacking(result)) } })
      .catch(cause => { if (!controller.signal.aborted) setError(errorMessage(cause)) })
    return () => { mounted.current = false; controller.abort() }
  }, [])

  const loadModels = useCallback((provider: string) => {
    if (requested.current.has(provider)) return
    requested.current.add(provider)
    void request<{ models: string[] }>(`/api/providers/${encodeURIComponent(provider)}/models`)
      .then(result => { if (mounted.current) setModels(previous => ({ ...previous, [provider]: result.models })) })
      .catch(cause => {
        requested.current.delete(provider)
        if (mounted.current) setError(errorMessage(cause))
      })
  }, [])

  const lacksCredentials = useCallback((provider: string) => unset.includes(provider), [unset])
  return <CatalogContext.Provider value={{ providers, models, error, loadModels, lacksCredentials }}>{children}</CatalogContext.Provider>
}

export function useCatalog() {
  const catalog = useContext(CatalogContext)
  if (!catalog) throw new Error('useCatalog needs a CatalogProvider')
  return catalog
}

// The models of one provider, read when a screen first needs them. Undefined until the list arrives.
export function useModels(provider: string | null) {
  const { models, loadModels } = useCatalog()
  useEffect(() => { if (provider) loadModels(provider) }, [provider, loadModels])
  return provider ? models[provider] : undefined
}
