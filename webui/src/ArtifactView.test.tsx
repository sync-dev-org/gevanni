import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { ArtifactView } from './ArtifactView'
import type { Artifact } from './types'

function artifact(mime: string, number: number): Artifact { return { number, mime_type: mime, digest: `sha256:${'a'.repeat(64)}`, size_bytes: 3, url: `/api/jobs/j/tasks/1/artifacts/${number}` } }

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })

test('[SP-GEVANNI-91] images, video, audio and JSON use their respective browser displays', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{"answer":"A bird"}', { headers: { 'Content-Type': 'application/json' } })))
  const { container } = render(<>{[
    artifact('image/png', 1), artifact('video/mp4', 2), artifact('audio/wav', 3), artifact('application/json', 4),
  ].map(item => <ArtifactView key={item.number} artifact={item} />)}</>)
  expect(screen.getByRole('img').getAttribute('src')).toBe('/api/jobs/j/tasks/1/artifacts/1')
  expect(container.querySelector('video')?.hasAttribute('controls')).toBe(true)
  expect(container.querySelector('video')?.getAttribute('src')).toBe('/api/jobs/j/tasks/1/artifacts/2')
  expect(container.querySelector('audio')?.hasAttribute('controls')).toBe(true)
  expect(container.querySelector('audio')?.getAttribute('src')).toBe('/api/jobs/j/tasks/1/artifacts/3')
  expect(await screen.findByText('{"answer":"A bird"}')).toBeTruthy()
})

test('[SP-GEVANNI-91] downloading preserves the file response MIME and bytes', async () => {
  const blobs: Blob[] = []
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL(blob: Blob) { blobs.push(blob); return 'blob:download' }
    static revokeObjectURL() {}
  })
  const click = vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  const api = vi.fn(async () => new Response(new Uint8Array([1, 3, 7]), { headers: { 'Content-Type': 'image/webp' } }))
  vi.stubGlobal('fetch', api)
  render(<ArtifactView artifact={artifact('image/png', 1)} />)
  await userEvent.click(screen.getByRole('button', { name: 'Download aaaaaaaaaaaa-1' }))
  expect(api).toHaveBeenCalledWith('/api/jobs/j/tasks/1/artifacts/1', expect.anything())
  expect(blobs[0].type).toBe('image/webp')
  expect([...new Uint8Array(await blobs[0].arrayBuffer())]).toEqual([1, 3, 7])
  expect(click).toHaveBeenCalledOnce()
})

test('[SP-GEVANNI-51] missing MIME keeps the provider filename usable for download', async () => {
  const downloads: string[] = []
  vi.stubGlobal('URL', class extends URL {
    static createObjectURL() { return 'blob:download' }
    static revokeObjectURL() {}
  })
  vi.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) { downloads.push(this.download) })
  vi.stubGlobal('fetch', vi.fn(async () => new Response('GLB', { headers: { 'Content-Type': 'application/octet-stream' } })))
  render(<ArtifactView artifact={{ ...artifact('application/octet-stream', 1), mime_type: null, filename: 'scene.glb' }} />)
  await userEvent.click(screen.getByRole('button', { name: 'Download scene.glb' }))
  expect(downloads).toEqual(['scene.glb'])
})
