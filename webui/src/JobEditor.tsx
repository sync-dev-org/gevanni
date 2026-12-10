import { useId, type Ref } from 'react'
import { useTranslation } from 'react-i18next'
import { SchemaForm } from './SchemaForm'
import { exportJob } from './download'
import { DEFAULT_ITERATIONS, DEFAULT_MAX_CONCURRENCY } from './jobDefaults'
import { parameterErrors, type JobDraft } from './useJobDraft'
import { Button } from './ui/Button'
import { TextField } from './ui/Controls'
import { ModelName } from './ModelName'
import { IssueLine } from './IssueLine'

type Props = { draft: JobDraft; headingRef?: Ref<HTMLHeadingElement>; onGenerate: () => void; source?: string }

// The inspector beside the results: one job of the screen's model being refined, with the generate action always in
// reach. `source` says where the form's values came from, such as the job whose result page this is.
export function JobEditor({ draft, headingRef, onGenerate, source }: Props) {
  const { t } = useTranslation('playground')
  const { provider, model, job, schema, issues, error, sending, uploadingId, notice, matrixText, matrixError, busy, blocked, unplaced, credentials } = draft
  const matrixMessage = matrixError || draft.jobFieldError('matrix_axes')
  // Why the form cannot send: the service lacks the provider's credentials, or the provider list could not be read.
  const unsendable = credentials === 'missing' || credentials === 'unknown'
  const messages = unplaced.length > 0 || error || notice
  const credentialsId = useId()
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
            ? <SchemaForm key={`${provider}:${model}`} schema={schema} value={job.parameters} disabled={busy} uploadingId={uploadingId} onUploadStateChange={draft.setUploadingId} errors={parameterErrors(issues, schema, job.parameters)} onChange={parameters => draft.updateJob({ parameters })} />
            : <p className="ui-description" role="status">{t('editor.loading')}</p>}
        </section>
        <section className="editor-section" aria-labelledby="run-heading">
          <h3 id="run-heading">{t('editor.run')}</h3>
          <div className="field-pair">
            <TextField label={t('editor.iterations')} type="number" min={1} value={job.iterations ?? DEFAULT_ITERATIONS} onValueChange={value => draft.updateJob({ iterations: Number(value) })} error={draft.jobFieldError('iterations')} disabled={busy} />
            <TextField label={t('editor.maxConcurrency')} type="number" min={1} value={job.max_concurrency ?? DEFAULT_MAX_CONCURRENCY} onValueChange={value => draft.updateJob({ max_concurrency: Number(value) })} error={draft.jobFieldError('max_concurrency')} disabled={busy} />
          </div>
          <div className="ui-field">
            <label className="ui-label" htmlFor="matrix-axes">{t('editor.matrixAxes')}</label>
            <textarea id="matrix-axes" className="ui-input matrix-input" rows={4} value={matrixText} disabled={busy} onChange={event => draft.updateMatrix(event.target.value)} aria-invalid={Boolean(matrixMessage) || undefined} aria-describedby="matrix-axes-help" />
            <p id="matrix-axes-help" className="ui-description">{t('editor.matrixHelp')}</p>
            {matrixMessage && <p className="ui-error" role="alert">{matrixMessage}</p>}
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
          <Button type="submit" variant="primary" disabled={blocked || credentials !== 'set'} aria-describedby={unsendable ? credentialsId : undefined}>{sending ? t('actions.sending') : t('actions.generate')}</Button>
        </div>
      </footer>
    </form>
  </aside>
}
