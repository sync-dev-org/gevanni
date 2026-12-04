// The screens and their URLs (SP-GEVANNI-128). A model ID keeps its own slashes in the path; each segment is
// percent-encoded only where the URL path needs it, so `kotoba-technologies/kotoba-stt/v1/speech-to-text` stays readable.
export const SCREEN_ROUTES = { home: '/', models: '/models', settings: '/settings', model: '/models/:provider/*', job: '/jobs/:jobId' } as const

// The Models screen, narrowed by the words of a search (`q`) and by chosen providers (`provider`, repeated).
export type ModelFilter = { query: string; providers: string[] }
export function readModelFilter(search: string): ModelFilter {
  const params = new URLSearchParams(search)
  return { query: params.get('q') ?? '', providers: params.getAll('provider') }
}
export function modelFilterSearch({ query, providers }: ModelFilter) {
  const params = new URLSearchParams()
  if (query.trim()) params.set('q', query)
  for (const provider of providers) params.append('provider', provider)
  const text = params.toString()
  return text ? `?${text}` : ''
}
export const modelsPath = (filter: ModelFilter) => SCREEN_ROUTES.models + modelFilterSearch(filter)

export const modelPath = (provider: string, model: string) => `/models/${encodeURIComponent(provider)}/${model.split('/').map(encodeURIComponent).join('/')}`
export const jobPath = (id: string) => `/jobs/${encodeURIComponent(id)}`

// The view a narrow screen shows first after a move; wide screens show both halves.
export type ScreenView = 'stage' | 'inspector'
export type ScreenState = { view?: ScreenView } | null
