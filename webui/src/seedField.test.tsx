import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { useState } from 'react'
import { afterEach, expect, test, vi } from 'vitest'
import type { RJSFSchema } from '@rjsf/utils'
import { SchemaForm } from './SchemaForm'
import { showPseudoLanguage } from './testI18n'

// A fal model's seed as the REST API returns it: an integer or null, marked as the model's seed field by ui.seed.
const seed = (bounds: RJSFSchema = { minimum: 0, maximum: 2147483647 }, title = 'Seed'): RJSFSchema & { ui: { seed: true } } =>
  ({ anyOf: [{ type: 'integer', ...bounds }, { type: 'null' }], default: null, title, description: 'Random seed for reproducibility.', ui: { seed: true } })
const one = (name: string, field: RJSFSchema): RJSFSchema => ({ type: 'object', properties: { [name]: field } })

function EditingForm({ schema, initial = {}, disabled }: { schema: RJSFSchema; initial?: Record<string, unknown>; disabled?: boolean }) {
  const [value, setValue] = useState(initial)
  return <><SchemaForm schema={schema} value={value} onChange={setValue} disabled={disabled} /><output data-testid="parameters">{JSON.stringify(value)}</output></>
}
const sent = () => JSON.parse(screen.getByTestId('parameters').textContent!) as Record<string, unknown>
const numberField = (name: string) => screen.getByRole('spinbutton', { name }) as HTMLInputElement
const newSeed = (name: string) => screen.getByRole('button', { name: `New seed for ${name}` })
const follows = (earlier: Element, later: Element) => Boolean(earlier.compareDocumentPosition(later) & Node.DOCUMENT_POSITION_FOLLOWING)

afterEach(() => { vi.restoreAllMocks() })

test('[SP-GEVANNI-167] an empty seed field says Random, and New seed beside it puts a whole number of its range in the field', async () => {
  render(<EditingForm schema={one('seed', seed())} />)
  const field = numberField('Seed')
  expect([field.value, field.placeholder]).toEqual(['', 'Random'])
  const button = newSeed('Seed')
  expect(button.textContent).toBe('New seed')
  expect(field.closest('.schema-field')!.contains(button), 'the button is part of the seed field').toBe(true)
  expect(follows(field, button), 'the button follows the number field').toBe(true)
  await userEvent.click(button)
  const value = sent().seed
  expect(Number.isInteger(value), `${value} is a whole number`).toBe(true)
  expect((value as number) >= 0 && (value as number) <= 2147483647).toBe(true)
  expect(field.value).toBe(String(value))
})

test.each([
  { range: 'both bounds', bounds: { minimum: 5, maximum: 9 }, ends: [5, 9] },
  { range: 'exclusive bounds', bounds: { exclusiveMinimum: 4, exclusiveMaximum: 10 }, ends: [5, 9] },
  { range: 'bounds a slider could show', bounds: { minimum: 0, maximum: 100 }, ends: [0, 100] },
  { range: 'only a lower bound', bounds: { minimum: 0 }, ends: [0, 2147483647] },
  { range: 'no bounds', bounds: {}, ends: [0, 2147483647] },
  { range: 'a lower bound of -1, which the provider reads as random, and an upper bound past the largest safe integer', bounds: { minimum: -1, maximum: 18446744073709552000 }, ends: [0, 2147483647] },
])('[SP-GEVANNI-167] New seed keeps to the seed field\'s range: $range', async ({ bounds, ends }) => {
  render(<EditingForm schema={one('seed', seed(bounds))} />)
  expect(screen.queryByRole('slider'), 'a seed takes a number field, not a slider').toBeNull()
  const random = vi.spyOn(Math, 'random')
  random.mockReturnValueOnce(0)
  await userEvent.click(newSeed('Seed'))
  const lowest = sent().seed
  random.mockReturnValueOnce(1 - Number.EPSILON)
  await userEvent.click(newSeed('Seed'))
  expect([lowest, sent().seed]).toEqual(ends)
})

test('[SP-GEVANNI-167] a seed typed in is sent as that number, and clearing the field returns it to empty, Random', async () => {
  render(<EditingForm schema={{ type: 'object', properties: {
    seed: seed(),
    // A seed that may not be null is left out of the job when cleared, which the service also reads as a random seed.
    variation: { type: 'integer', title: 'Variation', minimum: 0, ui: { seed: true } } as RJSFSchema,
  } }} initial={{ seed: 1234, variation: 7 }} />)
  const field = numberField('Seed')
  expect(field.value).toBe('1234')
  await userEvent.clear(field)
  await userEvent.type(field, '42')
  expect(sent()).toEqual({ seed: 42, variation: 7 })
  await userEvent.clear(field)
  await userEvent.clear(numberField('Variation'))
  expect(sent()).toEqual({ seed: null })
  expect([field.value, field.placeholder]).toEqual(['', 'Random'])
  expect([numberField('Variation').value, numberField('Variation').placeholder]).toEqual(['', 'Random'])
})

test('[SP-GEVANNI-167] only ui.seed makes a seed field: a field named seed without it stays a plain number field', async () => {
  render(<EditingForm schema={{ type: 'object', properties: {
    seed: { anyOf: [{ type: 'integer', minimum: 0, maximum: 2147483647 }, { type: 'null' }], default: null, title: 'Seed' },
    noise: seed({ minimum: 0, maximum: 2147483647 }, 'Noise'),
  } }} />)
  expect(numberField('Seed').placeholder).not.toBe('Random')
  expect(screen.queryByRole('button', { name: 'New seed for Seed' })).toBeNull()
  expect(numberField('Noise').placeholder).toBe('Random')
  await userEvent.click(newSeed('Noise'))
  expect([sent().seed ?? null, Number.isInteger(sent().noise)], 'New seed fills only its own field').toEqual([null, true])
})

test('[SP-GEVANNI-167] New seed is off while the form is', () => {
  render(<EditingForm schema={one('seed', seed())} disabled />)
  expect((newSeed('Seed') as HTMLButtonElement).disabled).toBe(true)
})

test('[SP-GEVANNI-167] the seed field\'s words come from the dictionary', async () => {
  await showPseudoLanguage()
  render(<EditingForm schema={one('seed', seed())} />)
  expect(numberField('Seed').placeholder).toBe('⟦Random⟧')
  expect(screen.getByRole('button', { name: '⟦New seed for Seed⟧' }).textContent).toBe('⟦New seed⟧')
})
