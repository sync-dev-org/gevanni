import { useEffect, useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate, useParams } from 'react-router'
import { JobEditor } from './JobEditor'
import { JobId } from './JobId'
import { ModelName } from './ModelName'
import { NotFound } from './NotFound'
import { jobPath, modelPath, type ScreenState } from './routes'
import { Screen, useScreenView } from './Screen'
import { TrialEntry } from './TrialHistory'
import { useJobDraft } from './useJobDraft'
import { useTrials, type Operation } from './useTrials'
import { Icon } from './ui/Icon'
import type { Trial } from './types'

// `/jobs/<job ID>`.
export function JobRoute() {
  const { jobId = '' } = useParams()
  return <JobScreen key={jobId} id={jobId} />
}

function JobScreen({ id }: { id: string }) {
  const { t } = useTranslation('playground')
  const history = useTrials({ job: id })
  const trial = history.trials[0]
  if (history.missing) return <NotFound message={t('notFound.job', { id })} />
  if (!trial) return <Screen title={id} crumbs={[{ label: <JobId id={id} className="crumb-id" /> }]} name={<JobId id={id} />}>
    <main className="history-panel">{history.error ? <p className="ui-error ui-message" role="alert">{history.error}</p> : <p className="ui-description" role="status">{t('job.loading')}</p>}</main>
  </Screen>
  return <JobResult trial={trial} history={history} />
}

// One job's result on the Stage, and a form holding what it sent in the inspector (SP-GEVANNI-128).
function JobResult({ trial, history }: { trial: Trial; history: ReturnType<typeof useTrials> }) {
  const { t } = useTranslation('playground')
  const navigate = useNavigate()
  const model = trial.job?.app_id ?? trial.model ?? ''
  const mounted = useRef(true)
  useEffect(() => { mounted.current = true; return () => { mounted.current = false } }, [])
  // Sending opens the new job's result page; the job on this page stays as it was.
  const draft = useJobDraft({ provider: trial.provider, model, initial: trial.job, onSubmitted: id => { if (mounted.current) navigate(jobPath(id), { state: { view: 'stage' } satisfies ScreenState }) } })
  const [view, show] = useScreenView('stage')
  const editorHeading = useRef<HTMLHeadingElement>(null)
  const back = modelPath(trial.provider, model)

  function restore() {
    if (!trial.job) return
    draft.restore(trial.job)
    show('inspector')
    editorHeading.current?.focus({ preventScroll: true })
    editorHeading.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }
  async function act(operation: Operation) {
    // A deleted job has no result page left, so the model's history opens in its place.
    if (await history.action(trial.id, operation) && operation === 'delete' && mounted.current) navigate(back, { replace: true })
  }

  return <Screen title={t('job.documentTitle', { model })} crumbs={[{ label: trial.provider }, { label: <ModelName id={model} />, to: back }, { label: <JobId id={trial.id} className="crumb-id" /> }]} name={<ModelName id={model} />} view={view} onView={show} switcher={{ stage: t('job.result'), inspector: t('actions.newJob') }}>
    <main className="history-panel job-result" aria-labelledby="result-heading">
      <div className="history-heading">
        <h1 id="result-heading">{t('job.result')}</h1>
        <Link className="back-link" to={back}><Icon name="arrowLeft" />{t('job.modelHistory')}</Link>
      </div>
      {history.error && <p className="ui-error ui-message history-error" role="alert">{history.error}</p>}
      <div className="trial-history" aria-busy={history.loading}>
        <TrialEntry trial={trial} schema={draft.schema} busy={history.busy.includes(trial.id)} onRestore={restore} onAction={operation => void act(operation)} />
      </div>
    </main>
    <JobEditor draft={draft} headingRef={editorHeading} onGenerate={() => void draft.generate()} source={t('job.source')} />
  </Screen>
}
