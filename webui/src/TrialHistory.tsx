import { useEffect, useState } from 'react'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import type { RJSFSchema } from '@rjsf/utils'
import { Link } from 'react-router'
import { ArtifactView } from './ArtifactView'
import { FailureMessage } from './Failure'
import { multiLine } from './SchemaForm'
import { JobId } from './JobId'
import { TrialSettings, fieldTitle, formatValue } from './TrialSettings'
import { exportJob } from './download'
import { DEFAULT_MAX_CONCURRENCY } from './jobDefaults'
import { formatDate, formatTime } from './i18n/format'
import { statusTone, useStatusLabel } from './status'
import type { Job, Task, Trial } from './types'
import { Button } from './ui/Button'
import { ConfirmDialog } from './ui/ConfirmDialog'
import { EmptyState, StatusBadge } from './ui/Display'
import { isMobile } from './ui/mobile'
import { Progress } from './ui/Progress'
import { jobPath } from './routes'
import { Selectable, type Selection } from './HistorySelection'
import type { Operation } from './useTrials'

type Props = {
  trials: Trial[]
  // The model's parameter schema, whose titles name the sent settings as the form names its fields.
  schema?: RJSFSchema
  busy: string[]
  loading: boolean
  onRestore: (trial: Trial) => void
  onAction: (id: string, operation: Operation) => void
}

// The nearest older trial of the same model, which is the step this trial refined.
function previousJob(trials: Trial[], index: number): Job | undefined {
  const trial = trials[index]
  return trials.slice(index + 1).find(older => older.job && older.provider === trial.provider && older.job.app_id === trial.job?.app_id)?.job
}

export function TrialHistory({ trials, schema, busy, loading, onRestore, onAction, selection }: Props & { selection?: Selection }) {
  const { t } = useTranslation('playground')
  if (!trials.length) return <div className="trial-history" aria-busy={loading}>
    <EmptyState title={loading ? t('model.loading') : t('model.empty')} description={t('model.emptyDescription')} />
  </div>
  return <div className="trial-history" aria-busy={loading}>
    {trials.map((trial, index) => <Selectable key={trial.id} selection={selection} trial={trial}><TrialEntry trial={trial} schema={schema} previous={previousJob(trials, index)} busy={busy.includes(trial.id)} linked onRestore={() => onRestore(trial)} onAction={operation => onAction(trial.id, operation)} /></Selectable>)}
  </div>
}

// The job states in which the service may still be working on a task: processing, or interrupted by a restart.
function cancellable(status: string) { return status === 'running' || status === 'interrupted' }

// The task states in which the service is generating; a task waits for a free slot in `waiting` (SP-GEVANNI-90).
const GENERATING = ['running', 'in_progress']

// Why a task of a processing job waits: the job already runs as many tasks as it allows at a time (its `max_concurrency`,
// SP-GEVANNI-88), or the service, whose own limit spans every job, has not started it yet.
function waitReason(trial: Trial, t: TFunction<'playground'>) {
  const limit = trial.job?.max_concurrency ?? DEFAULT_MAX_CONCURRENCY
  const generating = trial.tasks.filter(task => GENERATING.includes(task.status)).length
  return generating >= limit ? t('trial.waitingForJob', { count: limit }) : t('trial.waitingForService')
}

type EntryProps = { trial: Trial; schema?: RJSFSchema; previous?: Job; busy: boolean; linked?: boolean; onRestore: () => void; onAction: (operation: Operation) => void }

// Whether a parameter's schema is a text field, possibly unset, that the form writes over several lines (SP-GEVANNI-162).
function multiLineText(field: RJSFSchema | boolean | undefined) {
  if (!field || typeof field !== 'object') return false
  const types = Array.isArray(field.type) ? field.type : [field.type]
  const text = types.includes('string') || Boolean(field.anyOf?.some(option => typeof option === 'object' && option.type === 'string'))
  return text && multiLine(field)
}

// The prompt the job sent, when it sent one as text: its `prompt`, or for a model without one, the first text field its
// schema writes over several lines, such as the words to read aloud or a song's lyrics (SP-GEVANNI-162). Until the
// schema is read, the job's `prompt`.
function promptOf(job?: Job, schema?: RJSFSchema) {
  const fields = schema?.properties
  const key = !fields || 'prompt' in fields ? 'prompt' : Object.keys(fields).find(name => multiLineText(fields[name]))
  const prompt = key === undefined ? undefined : job?.parameters[key]
  return typeof prompt === 'string' && prompt.trim() ? prompt : ''
}

// One job: its slate, results, sent settings and operations. `linked` adds the way to its result page (SP-GEVANNI-128).
// The sent settings are open beside the result on wide screens; on phones the result comes first and the settings open
// on request. While they are closed, the slate shows the first lines of the prompt, so the prompt is always in sight.
export function TrialEntry({ trial, schema, previous, busy, linked, onRestore, onAction }: EntryProps) {
  const { t } = useTranslation('playground')
  const statusLabel = useStatusLabel()
  const [settingsOpen, setSettingsOpen] = useState(() => !isMobile())
  const model = trial.job?.app_id ?? trial.model
  const prompt = promptOf(trial.job, schema)
  return <article className="trial" data-trial-id={trial.id} data-status={trial.status} aria-label={`${model} ${trial.id}`}>
    <header className="trial-slate">
      <div className="trial-when">
        <StatusBadge tone={statusTone(trial.status)}>{statusLabel(trial.status)}</StatusBadge>
        {trial.accepted_at ? <time dateTime={trial.accepted_at}><span className="trial-time">{formatTime(trial.accepted_at)}</span>{' '}<span className="trial-date">{formatDate(trial.accepted_at)}</span></time> : <span className="trial-date">{t('trial.timeUnknown')}</span>}
      </div>
      <h3 className="trial-model">{model}</h3>
      {!settingsOpen && prompt && <p className="trial-prompt">{prompt}</p>}
      <p className="trial-meta"><span>{trial.provider}</span><JobId id={trial.id} className="trial-id" /></p>
    </header>
    <div className="trial-output">
      {trial.status === 'interrupted' && <p className="ui-notice ui-message">{t('trial.interrupted')}</p>}
      <div className="trial-results" data-count={trial.tasks.length}>{trial.tasks.map(task => <TaskResult key={task.number} task={task} schema={schema} pending={trial.status === 'running'} waitReason={waitReason(trial, t)} />)}</div>
    </div>
    {trial.job && <TrialSettings job={trial.job} schema={schema} previous={previous} open={settingsOpen} onOpenChange={setSettingsOpen} />}
    <footer className="trial-actions">
      <div className="trial-actions-group">
        {linked && <Button size="small" render={<Link to={jobPath(trial.id)} />}>{t('actions.openResult')}</Button>}
        <Button size="small" disabled={!trial.job || busy} onClick={onRestore}>{t('actions.reuse')}</Button>
        <Button size="small" variant="ghost" disabled={!trial.job || busy} onClick={() => trial.job && exportJob(trial.job)}>{t('actions.exportJobJson')}</Button>
      </div>
      <div className="trial-actions-group">
        {trial.status === 'interrupted' && <Button size="small" disabled={busy} onClick={() => onAction('fetch')}>{t('actions.fetch')}</Button>}
        {trial.status !== 'completed' && <Button size="small" variant="ghost" disabled={busy || trial.status === 'running'} onClick={() => onAction('retry')}>{t('actions.retry')}</Button>}
        {/* Only a job whose tasks may still be at work has anything to cancel (SP-GEVANNI-90). */}
        {cancellable(trial.status) && <Button size="small" variant="ghost" disabled={busy} onClick={() => onAction('cancel')}>{t('actions.cancel')}</Button>}
        <ConfirmDialog trigger={<Button size="small" variant="ghost" disabled={busy}>{t('actions.remove')}</Button>}
          title={t('removeJob.title')} description={t('removeJob.description')} cancelLabel={t('removeJob.keep')} confirmLabel={t('removeJob.confirm')}
          onConfirm={() => onAction('delete')} />
      </div>
    </footer>
  </article>
}

// The current time, read again each second while `ticking`.
function useNow(ticking: boolean) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!ticking) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [ticking])
  return now
}

function elapsedText(milliseconds: number, t: TFunction<'playground'>) {
  const total = Math.max(0, Math.floor(milliseconds / 1000))
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor(total / 60) % 60
  const seconds = total % 60
  if (hours) return t('trial.elapsedHours', { hours, minutes })
  return minutes ? t('trial.elapsedMinutes', { minutes, seconds }) : t('trial.elapsedSeconds', { seconds })
}

// A task the service is generating: how long its latest attempt has run, over a progress line that claims no amount,
// since providers report no share of the work done.
function TaskProgress({ startedAt }: { startedAt?: string | null }) {
  const { t } = useTranslation('playground')
  const start = startedAt ? Date.parse(startedAt) : NaN
  const now = useNow(Number.isFinite(start))
  const elapsed = Number.isFinite(start) ? elapsedText(now - start, t) : ''
  return <div className="task-progress">
    <p className="task-progress-text"><span>{t('trial.generating')}</span>{elapsed && <span className="task-elapsed">{elapsed}</span>}</p>
    <Progress label={t('trial.generating')} valueText={elapsed ? t('trial.generatingFor', { elapsed }) : t('trial.generating')} />
  </div>
}

// `pending` says the service is working on the task's job; `waitReason` is why a waiting task of it waits. The model's
// `schema` names the parameters of the task's matrix values by their titles, as Sent settings does.
function TaskResult({ task, schema, pending, waitReason }: { task: Task; schema?: RJSFSchema; pending: boolean; waitReason: string }) {
  const { t } = useTranslation('playground')
  const statusLabel = useStatusLabel()
  const generating = pending && GENERATING.includes(task.status) && !task.artifacts.length && !task.error
  const waiting = pending && task.status === 'waiting'
  return <section className="task" aria-label={t('trial.task', { number: task.number })}>
    <div className="task-caption">
      <span className="task-name">{t('trial.task', { number: task.number })}</span>
      {task.label && Object.entries(task.label).map(([key, value]) => <span key={key} className="task-label">{fieldTitle(schema, key)}: {formatValue(value, t('settings.unset'))}</span>)}
      <span className="task-status" data-tone={statusTone(task.status)}>{statusLabel(task.status)}</span>
    </div>
    {generating && <TaskProgress startedAt={task.attempts?.at(-1)?.started_at} />}
    {waiting && <p className="task-waiting">{waitReason}</p>}
    {task.artifacts.map(artifact => 'digest' in artifact
      ? <ArtifactView key={artifact.number} artifact={artifact} />
      : <div key={artifact.number} className="task-receipt"><p>{t('trial.destination', { destination: artifact.receipt.destination })}</p><pre>{JSON.stringify(artifact.receipt.metadata, null, 2)}</pre></div>)}
    <FailureMessage error={task.error} /><FailureMessage error={task.cancellation?.error} />
    {task.cancellation?.result && <p className="ui-description">{t('trial.cancellation', { status: statusLabel(task.cancellation.result.status) })}</p>}
    {task.helper_warnings?.map((warning, index) => <p className="ui-warning" key={index}>{warning.message}</p>)}
  </section>
}
