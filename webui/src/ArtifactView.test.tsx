import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { ArtifactView } from './ArtifactView'
import { fileUrl } from './api'

afterEach(() => { vi.unstubAllGlobals(); vi.restoreAllMocks() })

test('[SP-GEVANNI-91] images, video, audio and JSON use their respective browser displays', async () => {
  vi.stubGlobal('fetch', vi.fn(async () => new Response('{"answer":"A bird"}', { headers: { 'Content-Type': 'application/json' } })))
  const { container } = render(<>{[
    { path: 'output/bird image.png', mime_type: 'image/png' },
    { path: 'output/bird.mp4', mime_type: 'video/mp4' },
    { path: 'output/bird.wav', mime_type: 'audio/wav' },
    { path: 'output/bird.json', mime_type: 'application/json' },
  ].map(artifact => <ArtifactView key={artifact.path} artifact={artifact} />)}</>)
  expect(screen.getByRole('img').getAttribute('src')).toBe('/api/files/output/bird%20image.png')
  expect(container.querySelector('video')?.hasAttribute('controls')).toBe(true)
  expect(container.querySelector('video')?.getAttribute('src')).toBe('/api/files/output/bird.mp4')
  expect(container.querySelector('audio')?.hasAttribute('controls')).toBe(true)
  expect(container.querySelector('audio')?.getAttribute('src')).toBe('/api/files/output/bird.wav')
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
  render(<ArtifactView artifact={{ path: 'output/bird.png', mime_type: 'image/png' }} />)
  await userEvent.click(screen.getByRole('button', { name: 'Download bird.png' }))
  expect(api).toHaveBeenCalledWith(fileUrl('output/bird.png'), expect.anything())
  expect(blobs[0].type).toBe('image/webp')
  expect([...new Uint8Array(await blobs[0].arrayBuffer())]).toEqual([1, 3, 7])
  expect(click).toHaveBeenCalledOnce()
})
