import type { Failure } from './types'

export class ApiError extends Error {
  constructor(public status: number, public error: Failure) {
    super(error.message ?? error.issues?.map(issue => issue.message).join('\n') ?? `Request failed (${status})`)
  }
}

export async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, init)
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    throw new ApiError(response.status, payload?.error ?? { type: 'http_error', message: `Request failed (${response.status})` })
  }
  if (response.status === 204) return undefined as T
  return response.json() as Promise<T>
}

export function post<T>(path: string, payload?: unknown) {
  return request<T>(path, { method: 'POST', ...(payload === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload) }) })
}

export function fileUrl(path: string) {
  return `/api/files/${path.split('/').map(encodeURIComponent).join('/')}`
}

export function errorMessage(error: unknown) {
  return error instanceof Error ? error.message : 'Operation failed. Try again.'
}
