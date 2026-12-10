import { useId, type Ref } from 'react'
import { useTranslation } from 'react-i18next'
import { SchemaForm } from './SchemaForm'
import { exportJob } from './download'
import { DEFAULT_ITERATIONS, DEFAULT_MAX_CONCURRENCY } from './jobDefaults'
import { parameterErrors, type JobDraft } from './useJobDraft'
import { taskCount } from './matrix'
import { Button } from './ui/Button'
import { TextField } from './ui/Controls'
import { ModelName } from './ModelName'
import { IssueLine } from './IssueLine'

type Props = { draft: JobDraft; headingRef?: Ref<HTMLHeadingElement>; onGenerate: () => void; source?: string }

// A Run field the person emptied stays empty, as a parameter's number field does, and the next number typed becomes its
// value. A job without the field shows the service's default.
const shownCount = (value: number | null | undefined, fallback: number) => value === null ? '' : value ?? fallback
const typedCount = (text: string) => text === '' ? null : Number(text)

// The inspector beside the results: one job of the screen's model being refined, with the generate action always in
// reach. `source` says where the form's values came from, such as the job whose result page this is.
export function JobEditor({ draft, headingRef, onGenerate, source }: Props) {
  const { t } = useTranslation('playground')
  const { provider, model, job, schema, issues, error, sending, uploadingId, notice, axes, busy, blocked, unplaced, credentials } = draft
  // Why the form cannot send: the service lacks the provider's credentials, or the provider list could not be read.
  const unsendable = credentials === 'missing' || credentials === 'unknown'
  const messages = unplaced.length > 0 || error || notice
  const credentialsId = useId()
  const countId = useId()
  // How many tasks the job makes, by Generate (SP-GEVANNI-166): the product of the matrix's axes, as "3 × 2 = 6 tasks", or
  // its iterations without a matrix. A matrix of a shape the form cannot show has no count.
  const tasks = axes && taskCount(axes, job.iterations ?? DEFAULT_ITERATIONS)
  // The service makes one task for each combination of a matrix and does not use the job's iterations (SP-GEVANNI-42),
  // so while a field varies Iterations keeps its value but cannot be changed, and says why.
  const varied = (axes?.length ?? 0) > 0
  return <aside className="editor-panel" aria-labelledby="editor-heading">
    <form className="editor" aria-label={t('editor.label')} noValidate onSubmit={event => { event.preventDefault(); onGenerate() }}>
      <header className="editor-heading">
        <span className="editor-provider">{provider}</span>
        <h2 id="editor-heading" ref={headingRef} tabIndex={-1}><ModelName id={model} /></h2>
        {source && <p className="editor-source">{source}</p>}
      </header>
      {/* Why the form cannot send comes first, above the fields, and stays in view while they scroll (SP-GEVANNI-138). */}
      {unsendable && <div className="editor-notice">
        {credentials === 'missing' && <p id={credentialsId} className="ui-warning ui-message">{t('credentials.missingFor', { provider })}</p>}
        {credentials === 'unknown' && <p id={credentialsId} className="ui-error ui-message" role="alert">{t('credentials.unknownFor', { provider })}</p>}
      </div>}
      <div className="editor-body">
        <section className="editor-section" aria-labelledby="parameter-heading">
          <h3 id="parameter-heading">{t('editor.parameters')}</h3>
          {schema
            ? <SchemaForm key={`${provider}:${model}`} schema={schema} value={job.parameters} disabled={busy} uploadingId={uploadingId} onUploadStateChange={draft.setUploadingId} errors={parameterErrors(issues, schema, job.parameters)} onChange={parameters => draft.updateJob({ parameters })} matrix={axes ? { axes, onChange: draft.updateMatrix } : undefined} />
            : <p className="ui-description" role="status">{t('editor.loading')}</p>}
        </section>
        <section className="editor-section" aria-labelledby="run-heading">
          <h3 id="run-heading">{t('editor.run')}</h3>
          <div className="field-pair">
            <TextField label={t('editor.iterations')} type="number" min={1} value={shownCount(job.iterations, DEFAULT_ITERATIONS)} onValueChange={value => draft.updateJob({ iterations: typedCount(value) })} error={draft.jobFieldError('iterations')} disabled={busy || varied} description={varied ? t('editor.iterationsWithMatrix') : undefined} />
            <TextField label={t('editor.maxConcurrency')} type="number" min={1} value={shownCount(job.max_concurrency, DEFAULT_MAX_CONCURRENCY)} onValueChange={value => draft.updateJob({ max_concurrency: typedCount(value) })} error={draft.jobFieldError('max_concurrency')} disabled={busy} />
          </div>
        </section>
      </div>
      <footer className="editor-actions">
        {messages && <div className="editor-messages">
          {unplaced.length > 0 && <div className="ui-error ui-message" role="alert">{unplaced.map((issue, index) => <IssueLine key={index} issue={issue} />)}</div>}
          {error && <p className="ui-error ui-message" role="alert">{error}</p>}
          {notice && <p className="ui-notice ui-message" role="status">{notice}</p>}
        </div>}
        <div className="editor-buttons">
          {credentials === 'unknown' && <Button onClick={draft.reloadProviders}>{t('actions.reloadProviders')}</Button>}
          <Button disabled={blocked} onClick={() => exportJob(draft.submission)}>{t('actions.exportFormJson')}</Button>
          {tasks && <output id={countId} className="task-count">{tasks.sizes.length > 1 ? t('editor.taskProduct', { factors: tasks.sizes.join(t('editor.factorSeparator')), count: tasks.count }) : t('editor.taskCount', { count: tasks.count })}</output>}
          <Button type="submit" variant="primary" disabled={blocked || credentials !== 'set'} aria-describedby={unsendable ? credentialsId : tasks ? countId : undefined}>{sending ? t('actions.sending') : t('actions.generate')}</Button>
        </div>
      </footer>
    </form>
  </aside>
}
