import type { Job } from './types'

export function jobJSON(job: Job) {
  return JSON.stringify(job, null, 2) + '\n'
}

export function downloadBlob(blob: Blob, filename: string) {
  const url = URL.createObjectURL(blob)
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  document.body.appendChild(link)
  link.click()
  link.remove()
  // Give the browser time to start reading the object URL.
  setTimeout(() => URL.revokeObjectURL(url), 1000)
}

export function exportJob(job: Job) {
  downloadBlob(new Blob([jobJSON(job)], { type: 'application/json' }), `${job.slug || 'job'}.json`)
}
