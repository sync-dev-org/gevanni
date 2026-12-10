import { useRef } from 'react'
import { useTranslation } from 'react-i18next'
import { useLocation, useNavigate } from 'react-router'
import { useCatalog, useModels } from './catalog'
import { HistoryCount } from './HistoryCount'
import { JobEditor } from './JobEditor'
import { ModelName } from './ModelName'
import { NotFound } from './NotFound'
import { jobPath, modelsPath, readModelPath, type ScreenState } from './routes'
import { Screen, useScreenView } from './Screen'
import { TrialHistory } from './TrialHistory'
import { useJobDraft } from './useJobDraft'
import { SelectionBar, SelectionRefusals, useSelection } from './HistorySelection'
import { useTrials } from './useTrials'
import { Button } from './ui/Button'
import { EmptyState } from './ui/Display'
import type { Trial } from './types'

// `/models/<provider>/<model>`: the model ID is the rest of the path, slashes included.
export function ModelRoute() {
  const params = readModelPath(useLocation().pathname)
  if (!params) return <NotFound />
  const { provider, model } = params
  return <ModelCheck key={`${provider}\n${model}`} provider={provider} model={model} />
}

// Opens the model screen once the REST API's lists show that the provider and model exist. Until then the screen has no
// form, so nothing is sent; when the provider list could not be read, it says why and reads the list again on request
// (SP-GEVANNI-138).
function ModelCheck({ provider, model }: { provider: string; model: string }) {
  const { t } = useTranslation('playground')
  const { providers, error, credentials, reloadProviders } = useCatalog()
  const known = Boolean(providers?.includes(provider))
  const models = useModels(known ? provider : null)
  if (!model) return <NotFound />
  if (providers && !known) return <NotFound message={t('notFound.provider', { provider })} />
  if (models && !models.includes(model)) return <NotFound message={t('notFound.model', { provider, model })} models={modelsPath({ query: '', providers: [provider] })} />
  if (!models) return <Screen title={model} crumbs={[{ label: provider }, { label: <ModelName id={model} /> }]} name={<ModelName id={model} />}>
    <main className="history-panel">{credentials(provider) === 'unknown'
      ? <div role="alert"><EmptyState icon="warning" title={t('credentials.listUnavailable')} description={t('credentials.unknownFor', { provider })} action={<Button onClick={reloadProviders}>{t('actions.reloadProviders')}</Button>} /></div>
      : error ? <p className="ui-error ui-message" role="alert">{error}</p> : <p className="ui-description" role="status">{t('model.checking')}</p>}</main>
  </Screen>
  return <ModelScreen provider={provider} model={model} />
}

// The model's own history on the Stage and its job form in the inspector (SP-GEVANNI-128).
function ModelScreen({ provider, model }: { provider: string; model: string }) {
  const { t } = useTranslation('playground')
  const navigate = useNavigate()
  const history = useTrials({ provider, model })
  const selection = useSelection(history.trials, history.removeMany)
  const draft = useJobDraft({ provider, model, onSubmitted: () => history.reload(false) })
  const [view, show] = useScreenView('inspector')
  const editorHeading = useRef<HTMLHeadingElement>(null)
  const count = history.trials.length

  // Reusing a job's settings opens the job's result page, whose form holds them.
  function restore(trial: Trial) { navigate(jobPath(trial.id), { state: { view: 'inspector' } satisfies ScreenState }) }
  async function generate() { if (await draft.generate()) show('stage') }

  return <Screen title={model} crumbs={[{ label: provider }, { label: <ModelName id={model} /> }]} name={<ModelName id={model} />} view={view} onView={show} switcher={{ stage: <>{t('model.history')}<HistoryCount count={count} loading={history.loading} className="view-count" /></>, inspector: t('actions.newJob') }}>
    <main className="history-panel" aria-labelledby="history-heading">
      <div className="history-heading">
        <h1 id="history-heading">{t('model.history')}<HistoryCount count={count} loading={history.loading} className="history-count" /></h1>
        <div className="history-actions">
          {count > 0 && <SelectionBar selection={selection} />}
          <Button size="small" variant="ghost" disabled={history.loading} onClick={() => void history.reload()}>{t('actions.refresh')}</Button>
        </div>
      </div>
      {history.error && <p className="ui-error ui-message history-error" role="alert">{history.error}</p>}
      <SelectionRefusals selection={selection} trials={history.trials} />
      <TrialHistory trials={history.trials} schema={draft.schema} busy={history.busy} loading={history.loading} onRestore={restore} onAction={(id, action) => void history.action(id, action)} selection={selection} />
    </main>
    <JobEditor draft={draft} headingRef={editorHeading} onGenerate={() => void generate()} />
  </Screen>
}
