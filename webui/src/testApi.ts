import { vi } from 'vitest'
import falImage from './fixtures/fal-image.json'
import falEdit from './fixtures/fal-edit.json'
import openaiText from './fixtures/openai-text.json'
import openaiDecisions from './fixtures/openai-decisions.json'
import type { Job, Trial } from './types'

export const uploadedInput = { digest: `sha256:${"a".repeat(64)}`, filename: "reference.png", mime_type: "image/png" }

export const imageModel = 'alibaba/qwen-image-3/text-to-image'
export const editModel = 'alibaba/qwen-image-3/edit'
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
    if (url === '/api/providers') return json({ providers: ['fal', 'openai'] })
    if (url === '/api/providers/fal/models') return json({ models: [imageModel, editModel] })
    if (url === '/api/providers/openai/models') return json({ models: ['gpt-6.2-astra', 'gpt-6-luna'] })
    if (url.includes('/schema?')) {
      const model = new URL(url, 'http://localhost').searchParams.get('model')
      return json(model === imageModel ? falImage : model === editModel ? falEdit : model === 'gpt-6-luna' ? openaiDecisions : openaiText)
    }
    if (url === '/api/jobs') return json({ jobs: records.map(item => ({ ...item, model: item.job!.app_id })) })
    if (url.endsWith('/jobs/validate')) return json({ status: 'valid', app_id: imageModel })
    if (url === '/api/providers/fal/jobs') {
      const item = trial('submitted', 'running', '2026-11-30T01:03:00Z')
      item.job = JSON.parse(String(init?.body)) as Job
      records.unshift(item)
      return json({ id: item.id, status_url: `/api/jobs/${item.id}` }, 202)
    }
    const match = url.match(/^\/api\/jobs\/([^/]+)(?:\/(cancel|fetch|retry))?$/)
    if (match) {
      const item = records.find(record => record.id === match[1])!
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
    throw new Error(`Unexpected API request: ${init?.method ?? 'GET'} ${url}`)
  })
  vi.stubGlobal('fetch', api)
  return api
}
