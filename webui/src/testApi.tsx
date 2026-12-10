import { vi } from 'vitest'
import falImage from './fixtures/fal-image.json'
import falEdit from './fixtures/fal-edit.json'
import openaiText from './fixtures/openai-text.json'
import openaiDecisions from './fixtures/openai-decisions.json'
import type { Job, Trial } from './types'
import { act, fireEvent, render, screen, within } from '@testing-library/react'
import type { ReactElement } from 'react'
import { App } from './App'

export const uploadedInput = { digest: `sha256:${"a".repeat(64)}`, filename: "reference.png", mime_type: "image/png" }

export const imageModel = 'alibaba/qwen-image-3/text-to-image'
export const editModel = 'alibaba/qwen-image-3/edit'
export const speechModel = 'kotoba-technologies/kotoba-stt/v1/speech-to-text'
export const dottedModel = 'gemini-3.1-flash-image'
export const imageModelPath = `/models/fal/${imageModel}`
export const editModelPath = `/models/fal/${editModel}`

// Opens the WebUI at a URL as if it were typed into the browser.
export function renderAt(path: string, wrap: (app: ReactElement) => ReactElement = app => app) {
  window.history.replaceState(null, '', path)
  return render(wrap(<App />))
}
// The job list request, with or without the provider and model filter.
export function isJobList(url: string) { return url === '/api/jobs' || url.startsWith('/api/jobs?') }

// Opens a job's menu, the "…" on its slate, as a user presses it, and returns the menu. The names are the English
// dictionary's unless a test shows another language.
export async function openJobMenu(job: HTMLElement, names = { button: 'Open job menu', menu: 'Job actions' }) {
  await act(async () => { fireEvent.click(within(job).getByRole('button', { name: names.button })) })
  return screen.getByRole('menu', { name: names.menu })
}
// The names of the operations a job's menu offers, in their order. The menu closes again.
export async function jobMenuItems(job: HTMLElement) {
  const menu = await openJobMenu(job)
  const items = within(menu).getAllByRole('menuitem').map(item => item.textContent)
  await act(async () => { fireEvent.keyDown(menu, { key: 'Escape' }) })
  return items
}
// Chooses one of a job's operations from its menu.
export async function chooseJobAction(job: HTMLElement, name: string) {
  const menu = await openJobMenu(job)
  await act(async () => { fireEvent.click(within(menu).getByRole('menuitem', { name })) })
}

export const savedJob: Job = { app_id: imageModel, parameters: { prompt: 'A kingfisher', image_size: { width: 768, height: 512 } }, iterations: 2, max_concurrency: 2 }
export function trial(id = 'latest', status = 'completed', accepted_at: string | null = '2026-11-30T01:02:00Z'): Trial {
  return { id, provider: 'fal', accepted_at, status, job: structuredClone(savedJob), tasks: [{ number: 1, label: null, status: status === 'completed' ? 'completed' : 'in_progress', error: null, artifacts: status === 'completed' ? [{ number: 1, digest: `sha256:${'a'.repeat(64)}`, mime_type: 'image/png', size_bytes: 5, url: `/api/jobs/${id}/tasks/1/artifacts/1` }] : [], provider_result: { status: status === 'completed' ? 'completed' : 'in_progress', metadata: { seed: 23 }, reference: { request_id: id } } }] }
}
export function json(value: unknown, status = 200) {
  return new Response(JSON.stringify(value), { status, headers: { 'Content-Type': 'application/json' } })
}
export function mockApi(records: Trial[] = [], intercept?: (url: string, init?: RequestInit) => Response | Promise<Response> | undefined) {
  const api = vi.fn(async (input: string | URL | Request, init?: RequestInit) => {
    const url = String(input)
    const intercepted = intercept?.(url, init)
    if (intercepted !== undefined) return intercepted
    if (url === '/api/providers') return json({ providers: ['fal', 'openai', 'gemini'] })
    if (url === '/api/providers/fal/models') return json({ models: [imageModel, editModel, speechModel] })
    if (url === '/api/providers/openai/models') return json({ models: ['gpt-6.2-astra', 'gpt-6-luna'] })
    if (url === '/api/providers/gemini/models') return json({ models: ['gemini-nano-banana-2.1', dottedModel] })
    if (url.includes('/schema?')) {
      const model = new URL(url, 'http://localhost').searchParams.get('model')
      return json(model === imageModel ? falImage : model === editModel ? falEdit : model === 'gpt-6-luna' ? openaiDecisions : openaiText)
    }
    if (isJobList(url)) {
      // The service narrows the list to the provider and model in the query (SP-GEVANNI-130), and each item is the job's
      // record, as reading the job by its ID returns it (SP-GEVANNI-85).
      const query = new URL(url, 'http://localhost').searchParams
      const listed = records.filter(item => (!query.has('provider') || item.provider === query.get('provider')) && (!query.has('model') || item.job!.app_id === query.get('model')))
      return json({ jobs: listed })
    }
    if (url.endsWith('/jobs/validate')) return json({ status: 'valid', app_id: imageModel })
    const submission = url.match(/^\/api\/providers\/([^/]+)\/jobs$/)
    if (submission && init?.method === 'POST') {
      // The first accepted job is 'submitted'; later ones get their own IDs, as the service gives each job a new ID.
      const accepted = records.filter(record => record.id.startsWith('submitted')).length
      const item = trial(accepted ? `submitted-${accepted + 1}` : 'submitted', 'running', '2026-11-30T01:03:00Z')
      item.provider = submission[1]
      item.job = JSON.parse(String(init?.body)) as Job
      records.unshift(item)
      return json({ id: item.id, status_url: `/api/jobs/${item.id}` }, 202)
    }
    const match = url.match(/^\/api\/jobs\/([^/]+)(?:\/(cancel|fetch|retry))?$/)
    if (match) {
      const item = records.find(record => record.id === match[1])
      if (!item) return json({ error: { type: 'not_found', message: 'Job not found' } }, 404)
      if (init?.method === 'DELETE') {
        records.splice(records.indexOf(item), 1)
        return new Response(null, { status: 204 })
      }
      if (match[2]) {
        item.status = match[2] === 'fetch' ? 'completed' : 'cancelled'
        item.tasks = item.tasks.map(task => ({ ...task, status: item.status, artifacts: match[2] === 'fetch' ? [{ number: 1, digest: `sha256:${'a'.repeat(64)}`, size_bytes: 5, url: `/api/jobs/${item.id}/tasks/1/artifacts/1`, mime_type: 'image/png' }] : task.artifacts, provider_result: task.provider_result ? { ...task.provider_result, status: item.status } : null }))
      }
      return json(item)
    }
    // Unless a test answers it, the service has no settings API (SP-GEVANNI-139), as a service from before it.
    if (url === '/api/settings') return json({ error: { type: 'http_error', message: 'Not Found' } }, 404)
    throw new Error(`Unexpected API request: ${init?.method ?? 'GET'} ${url}`)
  })
  vi.stubGlobal('fetch', api)
  return api
}
