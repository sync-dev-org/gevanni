import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, test, vi } from 'vitest'
import { imageModel, mockApi, renderAt, trial } from './testApi'
import type { Artifact, Trial } from './types'

afterEach(() => { vi.unstubAllGlobals() })

function output(id: string, task: number, number: number, mime: string): Artifact {
  return { number, digest: `sha256:${String(number).repeat(64)}`, mime_type: mime, size_bytes: 9, url: `/api/jobs/${id}/tasks/${task}/artifacts/${number}` }
}
// A job with one image artifact, and one whose image is the third artifact of its second task, after a JSON file.
function records(): Trial[] {
  const picture = trial('picture')
  picture.tasks[0].artifacts = [output('picture', 1, 1, 'image/png')]
  const later = trial('later')
  later.tasks[0].artifacts = [output('later', 1, 1, 'application/json')]
  later.tasks.push({ ...structuredClone(later.tasks[0]), number: 2, artifacts: [output('later', 2, 2, 'application/json'), output('later', 2, 3, 'image/webp')] })
  return [picture, later]
}
const original = (artifact: string) => `/api/jobs/${artifact}`
const reduced = (artifact: string) => `/api/jobs/${artifact}/thumbnail`

async function tiles() {
  const history = await screen.findByRole('region', { name: /^History/ })
  await waitFor(() => expect(within(history).getAllByRole('link')).toHaveLength(2))
  return { history, picture: within(history).getAllByRole('link')[0], later: within(history).getAllByRole('link')[1] }
}
// Every URL an element in the area loads or links to.
function urls(area: HTMLElement) {
  return [...area.querySelectorAll('[src], [srcset], [href]')].flatMap(element => ['src', 'srcset', 'href'].map(name => element.getAttribute(name)).filter(Boolean))
}

test('[SP-GEVANNI-141] a history tile loads only the reduced image of its image artifact, never the original bytes, and the result page shows the original', async () => {
  const api = mockApi(records())
  renderAt('/')
  const { history, picture, later } = await tiles()
  expect(picture.querySelector('img')?.getAttribute('src')).toBe(reduced('picture/tasks/1/artifacts/1'))
  expect(later.querySelector('img')?.getAttribute('src')).toBe(reduced('later/tasks/2/artifacts/3'))
  for (const artifact of ['picture/tasks/1/artifacts/1', 'later/tasks/2/artifacts/3']) {
    expect(urls(history)).not.toContain(original(artifact))
    expect(api.mock.calls.map(([url]) => String(url))).not.toContain(original(artifact))
  }

  await userEvent.click(picture)
  const result = await screen.findByRole('article')
  await waitFor(() => expect(within(result).getByRole('img').getAttribute('src')).toBe(original('picture/tasks/1/artifacts/1')))
})

test('[SP-GEVANNI-141] when the reduced image does not load, the tile shows the artifact\'s kind', async () => {
  mockApi(records())
  renderAt('/')
  const { picture, later } = await tiles()
  fireEvent.error(picture.querySelector('img')!)
  await waitFor(() => expect(picture.querySelector('img')).toBeNull())
  expect(within(picture).getByText('Image')).toBeTruthy()
  // The job is completed, so its tile shows no state (SP-GEVANNI-128).
  expect(within(picture).queryByText('Completed')).toBeNull()
  expect(picture.textContent).toContain(imageModel)
  // The other tile keeps its reduced image.
  expect(later.querySelector('img')?.getAttribute('src')).toBe(reduced('later/tasks/2/artifacts/3'))
})
