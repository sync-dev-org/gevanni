import type { RJSFSchema } from '@rjsf/utils'
import { multiLine } from './SchemaForm'
import type { Job } from './types'

// Whether a parameter's schema is a text field, possibly unset, that the form writes over several lines (SP-GEVANNI-162).
function multiLineText(field: RJSFSchema | boolean | undefined) {
  if (!field || typeof field !== 'object') return false
  const types = Array.isArray(field.type) ? field.type : [field.type]
  const text = types.includes('string') || Boolean(field.anyOf?.some(option => typeof option === 'object' && option.type === 'string'))
  return text && multiLine(field)
}

// Whether the job sent a `prompt` of its own, so that its prompt needs no schema to be found.
export function sentPrompt(job?: Job) {
  const prompt = job?.parameters.prompt
  return typeof prompt === 'string' && prompt.trim() !== ''
}

// The prompt the job sent, when it sent one as text: its `prompt`, or for a model without one, the first text field its
// schema writes over several lines, such as the words to read aloud or a song's lyrics (SP-GEVANNI-128, 162). Until the
// schema is read, the job's `prompt`.
export function promptOf(job?: Job, schema?: RJSFSchema) {
  const fields = schema?.properties
  const key = !fields || 'prompt' in fields ? 'prompt' : Object.keys(fields).find(name => multiLineText(fields[name]))
  const prompt = key === undefined ? undefined : job?.parameters[key]
  return typeof prompt === 'string' && prompt.trim() ? prompt : ''
}
