import { useRef, useState } from 'react'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'
import type { RJSFSchema } from '@rjsf/utils'
import { Link } from 'react-router'
import { ArtifactView } from './ArtifactView'
import { FailureMessage } from './Failure'
import { JobId } from './JobId'
import { TrialSettings, fieldTitle, formatValue } from './TrialSettings'
import { exportJob } from './download'
import { useElapsed } from './elapsed'
import { DEFAULT_MAX_CONCURRENCY } from './jobDefaults'
import { formatDate, formatTime } from './i18n/format'
import { promptOf } from './prompt'
import { GENERATING, statusTone, useStatusLabel } from './status'
import type { Job, Task, Trial } from './types'
import { Button, IconButton } from './ui/Button'
import { ConfirmDialog } from './ui/ConfirmDialog'
import { Menu, type MenuItem } from './ui/Controls'
import { EmptyState, StatusBadge } from './ui/Display'
import { Icon } from './ui/Icon'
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

// The operations of a job that its slate keeps in the job menu, each only in a state that allows it (SP-GEVANNI-90):
// the way to its result page, reading the results of a job a restart interrupted, sending its unfinished tasks again
// while the service is not processing it, cancelling while the service may still be at work, and, in a group of its
// own, removing a job the service is not processing.
function menuGroups(trial: Trial, linked: boolean, onAction: (operation: Operation) => void, onRemove: () => void, t: TFunction<'playground'>): MenuItem[][] {
  const processing = trial.status === 'running'
  const unfinished = trial.tasks.filter(task => task.status !== 'completed').length
  const operations: MenuItem[] = []
  if (linked) operations.push({ label: t('actions.openResult'), render: <Link to={jobPath(trial.id)} /> })
  if (trial.status === 'interrupted') operations.push({ label: t('actions.fetch'), onSelect: () => onAction('fetch') })
  if (!processing && unfinished > 0) operations.push({ label: t('actions.retryUnfinished', { count: unfinished }), onSelect: () => onAction('retry') })
  if (cancellable(trial.status)) operations.push({ label: t('actions.cancel'), onSelect: () => onAction('cancel') })
  return [operations, processing ? [] : [{ label: t('actions.remove'), danger: true, onSelect: onRemove }]]
}

// Why a task of a processing job waits: the job already runs as many tasks as it allows at a time (its `max_concurrency`,
// SP-GEVANNI-88), or the service, whose own limit spans every job, has not started it yet.
function waitReason(trial: Trial, t: TFunction<'playground'>) {
  const limit = trial.job?.max_concurrency ?? DEFAULT_MAX_CONCURRENCY
  const generating = trial.tasks.filter(task => GENERATING.includes(task.status)).length
  return generating >= limit ? t('trial.waitingForJob', { count: limit }) : t('trial.waitingForService')
}

type EntryProps = { trial: Trial; schema?: RJSFSchema; previous?: Job; busy: boolean; linked?: boolean; onRestore: () => void; onAction: (operation: Operation) => void }

// One job: its slate, results, sent settings and operations. `linked` adds the way to its result page (SP-GEVANNI-128).
// The slate is headed by the first line of the prompt, so jobs of one model read apart by what they asked for, and names
// the model in the small line under it; a job that sent no prompt text is headed by its model. The sent settings are
// open beside the result on wide screens; on phones the result comes first and the settings open on request. The slate
// shows the two operations used most, Reuse settings and Export job JSON, and keeps the others in the job menu, whose
// "…" sits beside the heading as on a card, so the menu opens within the slate's column.
export function TrialEntry({ trial, schema, previous, busy, linked, onRestore, onAction }: EntryProps) {
  const { t } = useTranslation('playground')
  const statusLabel = useStatusLabel()
  const [settingsOpen, setSettingsOpen] = useState(() => !isMobile())
  const [removing, setRemoving] = useState(false)
  const menuButton = useRef<HTMLButtonElement>(null)
  const model = trial.job?.app_id ?? trial.model
  const headline = promptOf(trial.job, schema).trim().split(/\r?\n/)[0].trim()
  return <article className="trial" data-trial-id={trial.id} data-status={trial.status} aria-label={`${model} ${trial.id}`}>
    <header className="trial-slate">
      <div className="trial-when">
        <StatusBadge tone={statusTone(trial.status)}>{statusLabel(trial.status)}</StatusBadge>
        {trial.accepted_at ? <time dateTime={trial.accepted_at}><span className="trial-time">{formatTime(trial.accepted_at)}</span>{' '}<span className="trial-date">{formatDate(trial.accepted_at)}</span></time> : <span className="trial-date">{t('trial.timeUnknown')}</span>}
      </div>
      <div className="trial-heading">
        <h3 className="trial-title">{headline || model}</h3>
        {/* While an operation on the job is under way, none of the menu's can be sent again. */}
        <Menu label={t('trial.jobActions')} disabled={busy} groups={menuGroups(trial, Boolean(linked), onAction, () => setRemoving(true), t)}
          trigger={<IconButton ref={menuButton} size="small" variant="ghost" label={t('actions.openJobMenu')}><Icon name="more" strokeWidth={3} /></IconButton>} />
      </div>
      <p className="trial-meta">{headline && <span className="trial-model">{model}</span>}<span>{trial.provider}</span><JobId id={trial.id} className="trial-id" /></p>
    </header>
    <div className="trial-output">
      {trial.status === 'interrupted' && <p className="ui-notice ui-message">{t('trial.interrupted')}</p>}
      <div className="trial-results" data-count={trial.tasks.length}>{trial.tasks.map(task => <TaskResult key={task.number} task={task} schema={schema} pending={trial.status === 'running'} waitReason={waitReason(trial, t)} />)}</div>
    </div>
    {trial.job && <TrialSettings job={trial.job} schema={schema} previous={previous} open={settingsOpen} onOpenChange={setSettingsOpen} />}
    <footer className="trial-actions">
      <Button size="small" disabled={!trial.job || busy} onClick={onRestore}>{t('actions.reuse')}</Button>
      <Button size="small" variant="ghost" disabled={!trial.job || busy} onClick={() => trial.job && exportJob(trial.job)}>{t('actions.exportJobJson')}</Button>
      <ConfirmDialog open={removing} onOpenChange={setRemoving} returnFocus={menuButton}
        title={t('removeJob.title')} description={t('removeJob.description')} cancelLabel={t('removeJob.keep')} confirmLabel={t('removeJob.confirm')}
        onConfirm={() => onAction('delete')} />
    </footer>
  </article>
}

// A task the service is generating: how long its latest attempt has run, over a progress line that claims no amount,
// since providers report no share of the work done.
function TaskProgress({ startedAt }: { startedAt?: string | null }) {
  const { t } = useTranslation('playground')
  const elapsed = useElapsed(startedAt)
  return <div className="task-progress">
    <p className="task-progress-text"><span>{t('trial.generating')}</span>{elapsed && <span className="task-elapsed">{elapsed}</span>}</p>
    <Progress label={t('trial.generating')} valueText={elapsed ? t('trial.generatingFor', { elapsed }) : t('trial.generating')} />
  </div>
}

// `pending` says the service is working on the task's job; `waitReason` is why a waiting task of it waits. The model's
// `schema` names the parameters of the task's matrix values by their titles, as Sent settings does, and a value of null,
// which kept the parameter at the job's value, reads as the form names it. A task last recorded
// as generating or waiting in a job the service is no longer processing reads as interrupted, as the job does.
function TaskResult({ task, schema, pending, waitReason }: { task: Task; schema?: RJSFSchema; pending: boolean; waitReason: string }) {
  const { t } = useTranslation('playground')
  const statusLabel = useStatusLabel()
  const generating = pending && GENERATING.includes(task.status) && !task.artifacts.length && !task.error
  const waiting = pending && task.status === 'waiting'
  const status = !pending && (GENERATING.includes(task.status) || task.status === 'waiting') ? 'interrupted' : task.status
  return <section className="task" aria-label={t('trial.task', { number: task.number })}>
    <div className="task-caption">
      <span className="task-name">{t('trial.task', { number: task.number })}</span>
      {task.label && Object.entries(task.label).map(([key, value]) => <span key={key} className="task-label">{fieldTitle(schema, key)}: {formatValue(value, t('matrix.jobValue', { ns: 'schemaForm' }))}</span>)}
      <span className="task-status" data-tone={statusTone(status)}>{statusLabel(status)}</span>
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
