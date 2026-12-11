import { useEffect, useMemo, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { retrieveSchema, type ErrorSchema, type RJSFSchema } from '@rjsf/utils'
import validator from '@rjsf/validator-ajv8'
import { ApiError, errorMessage, post, request, schemaUrl } from './api'
import { useCatalog } from './catalog'
import { DEFAULT_ITERATIONS, DEFAULT_MAX_CONCURRENCY } from './jobDefaults'
import { axesOf, fieldsOf, incomplete, matrixOf, type Axis } from './matrix'
import { parameterChoices } from './SchemaForm'
import type { Issue, Job } from './types'

// The job's own fields, which the form's Run section shows and shows a validation failure beside. A failure of the
// matrix, which the parameters' fields write (SP-GEVANNI-166), shows with the failures the form cannot place.
const jobFields = ['iterations', 'max_concurrency']

// The job as the form holds it. A job field the person emptied is null, so that the field stays empty, while a job
// without the field shows the service's default.
type FormJob = Omit<Job, 'iterations' | 'max_concurrency'> & { iterations?: number | null; max_concurrency?: number | null }

// The job the form sends and exports leaves out a job field the person emptied, so the service uses its default
// (SP-GEVANNI-42), as a parameter's number field leaves out a value cleared from it.
function sentJob(job: FormJob) {
  return Object.fromEntries(Object.entries(job).filter(([name, value]) => !(value === null && jobFields.includes(name)))) as Job
}

// Pydantic locations can include union branch names, while rjsf error paths follow only the data.
export function parameterErrors(issues: Issue[], schema: RJSFSchema, parameters: Job['parameters']) {
  const errors: ErrorSchema = {}
  for (const issue of issues) {
    const location = [...(issue.location ?? [])]
    if (location[0] === 'parameters') location.shift()
    const name = location.shift()
    if (typeof name !== 'string' || !(name in (schema.properties ?? {}))) continue
    let target = errors[name] ??= {}
    let data: unknown = parameters[name]
    for (const part of location) {
      if (data !== null && typeof data === 'object' && part in data) {
        target = target[String(part)] ??= {}
        data = (data as Record<string, unknown>)[part]
      }
    }
    ;(target.__errors ??= []).push(issue.message)
  }
  return errors
}

// Empty optional arrays represent an unset input. Keep the editing value (including an empty
// multi-file control) in the form, and omit it only from the job sent or exported.
function submissionParameters(schema: RJSFSchema, value: unknown, root = schema): unknown {
  if (value === null || typeof value !== 'object') return value
  const resolved = retrieveSchema(validator, schema, root, value)
  if (Array.isArray(value)) {
    const items = resolved.items
    return items && !Array.isArray(items) && typeof items === 'object'
      ? value.map(item => submissionParameters(items, item, root)) : value
  }
  return Object.fromEntries(Object.entries(value).flatMap(([name, item]) => {
    const field = resolved.properties?.[name]
    if (!field || typeof field === 'boolean') return [[name, item]]
    if (!resolved.required?.includes(name) && Array.isArray(item) && item.length === 0) return []
    return [[name, submissionParameters(field, item, root)]]
  }))
}

const newJob = (model: string): Job => ({ app_id: model, parameters: {}, iterations: DEFAULT_ITERATIONS, max_concurrency: DEFAULT_MAX_CONCURRENCY })

// A matrix names only fields the job's parameters hold (SP-GEVANNI-44): a varied field without a value in the form is
// sent as null, which every value but the job's value replaces.
function withVariedFields(parameters: Job['parameters'], axes: Axis[]) {
  const varied = axes.flatMap(fieldsOf).filter(field => parameters[field] === undefined)
  return varied.length === 0 ? parameters : { ...parameters, ...Object.fromEntries(varied.map(field => [field, null])) }
}

type DraftOptions = {
  provider: string
  model: string
  // The settings the form opens with, such as a job's sent settings on its result page (SP-GEVANNI-128).
  initial?: Job
  // Called with the accepted job's ID.
  onSubmitted: (id: string) => unknown
}

// The job being refined in the editor for one provider and model: the schema form, validation and submission.
export function useJobDraft({ provider, model, initial, onSubmitted }: DraftOptions) {
  const { t } = useTranslation('playground')
  const [job, setJob] = useState<FormJob>(() => initial ? structuredClone(initial) : newJob(model))
  const [schema, setSchema] = useState<RJSFSchema>()
  const [issues, setIssues] = useState<Issue[]>([])
  const [error, setError] = useState('')
  const [sending, setSending] = useState(false)
  const [uploadingId, setUploadingId] = useState<string | null>(null)
  const [notice, setNotice] = useState('')
  const busy = sending || uploadingId !== null
  // A matrix of a shape the form cannot show stays as it is until the person varies a field (axesOf).
  const axes = axesOf(job.matrix_axes)
  const choices = useMemo(() => schema ? parameterChoices(schema) : () => null, [schema])
  const waiting = incomplete(axes ?? [], choices)
  // The form sends a job only once the REST API has listed the provider without reporting that the service lacks its
  // credentials (SP-GEVANNI-138): not while the provider list is on its way or could not be read.
  const { credentials: credentialsOf, reloadProviders } = useCatalog()
  const credentials = credentialsOf(provider)

  useEffect(() => {
    setSchema(undefined)
    const controller = new AbortController()
    void request<RJSFSchema>(schemaUrl(provider, model), { signal: controller.signal }).then(result => {
      if (!controller.signal.aborted) setSchema(result)
    }).catch(error => { if (!controller.signal.aborted) setError(errorMessage(error)) })
    return () => controller.abort()
  }, [provider, model])

  function clearErrors() { setIssues([]); setError(''); setNotice('') }
  function updateJob(patch: Partial<FormJob>) { setJob(previous => ({ ...previous, ...patch })); clearErrors() }

  // Puts a job's sent settings back into the form.
  function restore(saved: Job) {
    setJob(structuredClone(saved))
    clearErrors()
    setNotice(t('editor.restored'))
  }

  // The matrix the parameters' Vary switches write. Without axes the job has no matrix.
  function updateMatrix(next: Axis[]) {
    setJob(({ matrix_axes: _matrix, ...previous }) => {
      const matrix = matrixOf(next)
      return matrix ? { ...previous, matrix_axes: matrix } : previous
    })
    clearErrors()
  }

  const sent = sentJob(job)
  const submission: Job = schema ? { ...sent, parameters: withVariedFields(submissionParameters(schema, job.parameters) as Job['parameters'], axes ?? []) } : sent

  // Resolves true once the service has accepted the job.
  async function generate() {
    if (!schema || busy || waiting || credentials !== 'set') return false
    setSending(true)
    clearErrors()
    try {
      const base = `/api/providers/${encodeURIComponent(provider)}/jobs`
      await post(`${base}/validate`, submission)
      const result = await post<{ id: string; status_url: string }>(base, submission)
      setNotice(t('editor.accepted', { id: result.id }))
      await onSubmitted(result.id)
      return true
    } catch (error) {
      if (error instanceof ApiError && error.error.issues?.length) setIssues(error.error.issues)
      else setError(errorMessage(error))
      return false
    } finally { setSending(false) }
  }

  const jobFieldError = (name: string) => issues.filter(issue => issue.location?.[0] === name).map(issue => issue.message).join('\n') || undefined
  const unplaced = issues.filter(issue => !issue.location?.length || (!jobFields.includes(String(issue.location[0])) && !(String(issue.location[0] === 'parameters' ? issue.location[1] : issue.location[0]) in (schema?.properties ?? {}))))

  return {
    provider, model, job, submission, schema, issues, error, sending, uploadingId, notice, axes, busy, credentials, reloadProviders,
    // A value of a varied field that waits to be entered or chosen keeps the job from being sent or exported.
    blocked: !schema || busy || waiting,
    updateJob, updateMatrix, restore, generate, setUploadingId, jobFieldError, unplaced,
  }
}

export type JobDraft = ReturnType<typeof useJobDraft>
