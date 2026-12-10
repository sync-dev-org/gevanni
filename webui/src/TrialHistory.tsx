import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { ArtifactView } from './ArtifactView'
import { FailureMessage } from './Failure'
import { TrialSettings, formatValue } from './TrialSettings'
import { exportJob } from './download'
import { formatDate, formatTime } from './i18n/format'
import { statusTone, useStatusLabel } from './status'
import type { Job, Task, Trial } from './types'
import { Button } from './ui/Button'
import { ConfirmDialog } from './ui/ConfirmDialog'
import { EmptyState, StatusBadge } from './ui/Display'
import { jobPath } from './routes'
import { Selectable, type Selection } from './HistorySelection'
import type { Operation } from './useTrials'

type Props = {
  trials: Trial[]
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

export function TrialHistory({ trials, busy, loading, onRestore, onAction, selection }: Props & { selection?: Selection }) {
  const { t } = useTranslation('playground')
  if (!trials.length) return <div className="trial-history" aria-busy={loading}>
    <EmptyState title={loading ? t('model.loading') : t('model.empty')} description={t('model.emptyDescription')} />
  </div>
  return <div className="trial-history" aria-busy={loading}>
    {trials.map((trial, index) => <Selectable key={trial.id} selection={selection} trial={trial}><TrialEntry trial={trial} previous={previousJob(trials, index)} busy={busy.includes(trial.id)} linked onRestore={() => onRestore(trial)} onAction={operation => onAction(trial.id, operation)} /></Selectable>)}
  </div>
}

// The job states in which the service may still be working on a task: processing, or interrupted by a restart.
function cancellable(status: string) { return status === 'running' || status === 'interrupted' }

type EntryProps = { trial: Trial; previous?: Job; busy: boolean; linked?: boolean; onRestore: () => void; onAction: (operation: Operation) => void }

// One job: its slate, results, sent settings and operations. `linked` adds the way to its result page (SP-GEVANNI-128).
export function TrialEntry({ trial, previous, busy, linked, onRestore, onAction }: EntryProps) {
  const { t } = useTranslation('playground')
  const statusLabel = useStatusLabel()
  const model = trial.job?.app_id ?? trial.model
  return <article className="trial" data-trial-id={trial.id} data-status={trial.status} aria-label={`${model} ${trial.id}`}>
    <header className="trial-slate">
      <div className="trial-when">
        <StatusBadge tone={statusTone(trial.status)}>{statusLabel(trial.status)}</StatusBadge>
        {trial.accepted_at ? <time dateTime={trial.accepted_at}><span className="trial-time">{formatTime(trial.accepted_at)}</span>{' '}<span className="trial-date">{formatDate(trial.accepted_at)}</span></time> : <span className="trial-date">{t('trial.timeUnknown')}</span>}
      </div>
      <h3 className="trial-model">{model}</h3>
      <p className="trial-meta"><span>{trial.provider}</span><span className="trial-id">{trial.id}</span></p>
    </header>
    <div className="trial-output">
      {trial.status === 'interrupted' && <p className="ui-notice ui-message">{t('trial.interrupted')}</p>}
      <div className="trial-results" data-count={trial.tasks.length}>{trial.tasks.map(task => <TaskResult key={task.number} task={task} pending={trial.status === 'running'} />)}</div>
    </div>
    {trial.job && <TrialSettings job={trial.job} previous={previous} />}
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

function TaskResult({ task, pending }: { task: Task; pending: boolean }) {
  const { t } = useTranslation('playground')
  const statusLabel = useStatusLabel()
  const waiting = pending && !task.artifacts.length && !task.error
  return <section className="task" aria-label={t('trial.task', { number: task.number })}>
    <div className="task-caption">
      <span className="task-name">{t('trial.task', { number: task.number })}</span>
      {task.label && Object.entries(task.label).map(([key, value]) => <span key={key} className="task-label">{key}: {formatValue(value, t('settings.unset'))}</span>)}
      <span className="task-status" data-tone={statusTone(task.status)}>{statusLabel(task.status)}</span>
    </div>
    {waiting && <div className="task-placeholder" aria-hidden />}
    {task.artifacts.map(artifact => 'digest' in artifact
      ? <ArtifactView key={artifact.number} artifact={artifact} />
      : <div key={artifact.number} className="task-receipt"><p>{t('trial.destination', { destination: artifact.receipt.destination })}</p><pre>{JSON.stringify(artifact.receipt.metadata, null, 2)}</pre></div>)}
    <FailureMessage error={task.error} /><FailureMessage error={task.cancellation?.error} />
    {task.cancellation?.result && <p className="ui-description">{t('trial.cancellation', { status: statusLabel(task.cancellation.result.status) })}</p>}
    {task.helper_warnings?.map((warning, index) => <p className="ui-warning" key={index}>{warning.message}</p>)}
  </section>
}
