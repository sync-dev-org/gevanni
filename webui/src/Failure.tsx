import { Fragment, useId } from 'react'
import { useTranslation } from 'react-i18next'
import { IssueLine } from './IssueLine'
import { formatValue } from './TrialSettings'
import { useStatusLabel } from './status'
import type { Failure } from './types'

// Names for the fields of the REST API's failure records (`error_payload` in `gevanni.server.failures`, SP-GEVANNI-39,
// 74). A field the WebUI does not know is shown under the name the service gave it.
const fieldLabels = {
  status: 'failure.fields.status', request_id: 'failure.fields.request_id', status_code: 'failure.fields.status_code',
  code: 'failure.fields.code', message: 'failure.fields.message', retryable: 'failure.fields.retryable',
  retry_after: 'failure.fields.retry_after', kind: 'failure.fields.kind', operation: 'failure.fields.operation',
} as const
// Failures that bring no message of the service's own. A provider API error's `message` is the provider's text, which
// is shown with its other fields.
const titles = { api_error: 'failure.types.api_error', job_validation: 'failure.types.job_validation' } as const
// Fields shown in their own way rather than in the list of fields.
const structural = ['type', 'issues', 'cause']

// The first sentence of a text, as the Unicode rules for sentence boundaries find it.
function firstSentence(text: string) {
  const [first] = new Intl.Segmenter(undefined, { granularity: 'sentence' }).segment(text.trim())
  return first ? first.segment.trim() : ''
}

// The first sentence of the reason a failure gives, for a short mention such as a history tile (SP-GEVANNI-128). The
// reason is the failure the record's causes lead to, since a failure that holds a cause, such as a failure after the
// provider accepted the generation, says only where the work stopped. A failure is told by its message, or without one,
// by its first issue or the name of its kind, as its full record names it.
export function useFailureReason() {
  const { t } = useTranslation('playground')
  return (error: Failure) => {
    let reason = error
    while (reason.cause) reason = reason.cause
    const text = reason.message || reason.issues?.[0]?.message
      || (Object.hasOwn(titles, reason.type) ? t(titles[reason.type as keyof typeof titles]) : reason.type)
    return firstSentence(text)
  }
}

// A task's failure or failed cancellation, with every field of the record and of the failure that caused it.
export function FailureMessage({ error }: { error?: Failure | null }) {
  if (!error) return null
  return <div className="ui-error ui-message failure"><FailureDetails error={error} /></div>
}

function FailureDetails({ error }: { error: Failure }) {
  const { t } = useTranslation('playground')
  const statusLabel = useStatusLabel()
  const causeId = useId()
  const leadsWithMessage = error.type !== 'api_error' && error.message != null
  const summary = leadsWithMessage ? error.message : Object.hasOwn(titles, error.type) ? t(titles[error.type as keyof typeof titles]) : error.type
  const fields = Object.entries(error).filter(([key, value]) => value != null && !structural.includes(key) && !(key === 'message' && leadsWithMessage))
  const label = (key: string) => Object.hasOwn(fieldLabels, key) ? t(fieldLabels[key as keyof typeof fieldLabels]) : key
  const show = (key: string, value: unknown) => {
    if (key === 'status' && typeof value === 'string') return statusLabel(value)
    if (key === 'retryable' && typeof value === 'boolean') return t(value ? 'failure.yes' : 'failure.no')
    if (key === 'retry_after' && typeof value === 'number') return t('failure.seconds', { seconds: value })
    return formatValue(value, t('unset', { ns: 'schemaForm' }))
  }
  return <>
    <p className="failure-summary">{summary}</p>
    {error.issues?.map((issue, index) => <IssueLine key={index} issue={issue} />)}
    {fields.length > 0 && <dl className="failure-fields">
      {fields.map(([key, value]) => <Fragment key={key}><dt>{label(key)}</dt><dd>{show(key, value)}</dd></Fragment>)}
    </dl>}
    {error.cause && <div className="failure-cause" role="group" aria-labelledby={causeId}>
      <p id={causeId} className="failure-cause-title">{t('failure.cause')}</p>
      <FailureDetails error={error.cause} />
    </div>}
  </>
}
