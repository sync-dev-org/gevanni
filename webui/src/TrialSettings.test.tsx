import { render, screen, within } from '@testing-library/react'
import { MemoryRouter } from 'react-router'
import { expect, test } from 'vitest'
import { TrialHistory } from './TrialHistory'
import { editModel, trial, uploadedInput } from './testApi'

function settings(id: string) {
  const row = screen.getAllByRole('article').find(item => item.getAttribute('data-trial-id') === id)!
  return within(row)
}

test('[SP-GEVANNI-90] each trial lists its sent settings and marks the values changed since the same model\'s previous trial', () => {
  const newest = trial('newest')
  newest.job!.parameters = { ...newest.job!.parameters, prompt: 'A heron' }
  const other = trial('other')
  other.job!.app_id = editModel
  other.job!.parameters = { prompt: 'Edit', image_urls: [uploadedInput] }
  const oldest = trial('oldest')
  render(<MemoryRouter><TrialHistory trials={[newest, other, oldest]} busy={[]} loading={false} onRestore={() => {}} onAction={() => {}} /></MemoryRouter>)

  expect(settings('newest').getByText('1 change from this model’s previous job')).toBeTruthy()
  expect(settings('newest').getByText('A heron').textContent).toBe('A heron (changed)')
  expect(settings('newest').getByText('{"width":768,"height":512}').textContent).toBe('{"width":768,"height":512}')
  expect(settings('other').getByText('reference.png')).toBeTruthy()
  expect(settings('other').queryByText(/previous job|\(changed\)/)).toBeNull()
  expect(settings('oldest').getByText('A kingfisher')).toBeTruthy()
  expect(settings('oldest').queryByText(/previous job|\(changed\)/)).toBeNull()
})

test('[SP-GEVANNI-90] a parameter the same model\'s previous trial set and this trial left out is listed as unset and changed', () => {
  const newest = trial('newest')
  newest.job!.parameters = { prompt: 'A kingfisher' }
  render(<MemoryRouter><TrialHistory trials={[newest, trial('oldest')]} busy={[]} loading={false} onRestore={() => {}} onAction={() => {}} /></MemoryRouter>)

  expect(settings('newest').getByText('1 change from this model’s previous job')).toBeTruthy()
  expect(settings('newest').getByText('image_size').nextElementSibling?.textContent).toBe('Not set (changed)')
})
