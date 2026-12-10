import i18n from './i18n'
import type { Failure } from './types'

const t = i18n.getFixedT(null, 'playground')

export class ApiError extends Error {
  constructor(public status: number, public error: Failure) {
    super(error.message ?? error.issues?.map(issue => issue.message).join('\n') ?? t('errors.requestFailed', { status }))
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init)
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    throw new ApiError(response.status, payload?.error ?? { type: 'http_error', message: t('errors.requestFailed', { status: response.status }) })
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export function post<T>(path: string, payload?: unknown) {
  return request<T>(path, { method: 'POST', ...(payload === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }) })
}

export function put<T>(path: string, payload: unknown) {
  return request<T>(path, { method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) })
}

// The JSON Schema of a model's parameters (SP-GEVANNI-64).
export function schemaUrl(provider: string, model: string) {
  return `/api/providers/${encodeURIComponent(provider)}/schema?model=${encodeURIComponent(model)}`
}

// The service's reduced JPEG of an image or video artifact, made and cached on the first request (SP-GEVANNI-141).
export function thumbnailUrl(job: string, task: number, artifact: number) {
  return `/api/jobs/${encodeURIComponent(job)}/tasks/${task}/artifacts/${artifact}/thumbnail`
}

export function fileUrl(path: string) {
  return `/api/files/${path.split('/').map(encodeURIComponent).join('/')}`
}

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : t('errors.generic')
}
