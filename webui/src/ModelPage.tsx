import { useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { useNavigate, useParams } from 'react-router'
import { useCatalog, useModels } from './catalog'
import { JobEditor } from './JobEditor'
import { ModelName } from './ModelName'
import { NotFound } from './NotFound'
import { jobPath, type ScreenState } from './routes'
import { Screen, useScreenView } from './Screen'
import { TrialHistory } from './TrialHistory'
import { useJobDraft } from './useJobDraft'
import { useTrials } from './useTrials'
import { Button } from './ui/Button'
import type { Trial } from './types'

// `/models/<provider>/<model>`: the model ID is the rest of the path, slashes included.
export function ModelRoute() {
  const params = useParams()
  const provider = params.provider ?? ''
  const model = params['*'] ?? ''
  return <ModelCheck key={`${provider}\n${model}`} provider={provider} model={model} />
}

// Opens the model screen once the REST API's lists show that the provider and model exist.
function ModelCheck({ provider, model }: { provider: string; model: string }) {
  const { t } = useTranslation('playground')
  const { providers, error } = useCatalog()
  const known = Boolean(providers?.includes(provider))
  const models = useModels(known ? provider : null)
  if (!model) return <NotFound />
  if (providers && !known) return <NotFound message={t('notFound.provider', { provider })} />
  if (models && !models.includes(model)) return <NotFound message={t('notFound.model', { provider, model })} />
  if (!models) return <Screen title={model} crumbs={[{ label: provider }, { label: <ModelName id={model} /> }]}>
    <main className="history-panel">{error ? <p className="ui-error ui-message" role="alert">{error}</p> : <p className="ui-description" role="status">{t('model.checking')}</p>}</main>
  </Screen>
  return <ModelScreen provider={provider} model={model} />
}

// The model's own history on the Stage and its job form in the inspector (SP-GEVANNI-128).
function ModelScreen({ provider, model }: { provider: string; model: string }) {
  const { t } = useTranslation('playground')
  const navigate = useNavigate()
  const history = useTrials({ provider, model })
  const draft = useJobDraft({ provider, model, onSubmitted: () => history.reload(false) })
  const [view, show] = useScreenView('inspector')
  const editorHeading = useRef<HTMLHeadingElement>(null)
  const count = history.trials.length

  // Reusing a job's settings opens the job's result page, whose form holds them.
  function restore(trial: Trial) { navigate(jobPath(trial.id), { state: { view: 'inspector' } satisfies ScreenState }) }
  async function generate() { if (await draft.generate()) show('stage') }

  return <Screen title={model} crumbs={[{ label: provider }, { label: <ModelName id={model} /> }]} view={view} onView={show} switcher={{ stage: <>{t('model.history')}{' '}<span className="view-count">{count}</span></>, inspector: t('actions.newJob') }}>
    <main className="history-panel" aria-labelledby="history-heading">
      <div className="history-heading">
        <h1 id="history-heading">{t('model.history')}{' '}<span className="history-count">{count}</span></h1>
        <Button size="small" variant="ghost" disabled={history.loading} onClick={() => void history.reload()}>{t('actions.refresh')}</Button>
      </div>
      {history.error && <p className="ui-error ui-message history-error" role="alert">{history.error}</p>}
      <TrialHistory trials={history.trials} busy={history.busy} loading={history.loading} onRestore={restore} onAction={(id, action) => void history.action(id, action)} />
    </main>
    <JobEditor draft={draft} headingRef={editorHeading} onGenerate={() => void generate()} />
  </Screen>
}
