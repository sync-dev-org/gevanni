import { useTranslation } from 'react-i18next'
import { HistoryCount } from './HistoryCount'
import { JobTiles } from './JobTiles'
import { RecentModels } from './RecentModels'
import { Screen, useScreenView } from './Screen'
import { SelectionBar, SelectionRefusals, useSelection } from './HistorySelection'
import { useTrials } from './useTrials'
import { Button } from './ui/Button'
import { EmptyState } from './ui/Display'

// `/`: the history across every provider and model on the Stage, and model search and the recently used models in the
// inspector (SP-GEVANNI-128). A narrow screen opens on the history.
export function HomePage() {
  const { t } = useTranslation('playground')
  const history = useTrials('all')
  const selection = useSelection(history.trials, history.removeMany)
  const [view, show] = useScreenView('stage')
  const count = history.trials.length
  return <Screen title={t('home.title')} name={t('home.title')} view={view} onView={show} switcher={{ stage: <>{t('home.history')}<HistoryCount count={count} loading={history.loading} className="view-count" /></>, inspector: t('home.models') }}>
    <main className="history-panel">
      <section aria-labelledby="history-heading">
        <div className="history-heading">
          <h1 id="history-heading">{t('home.history')}<HistoryCount count={count} loading={history.loading} className="history-count" /></h1>
          <div className="history-actions">
            {count > 0 && <SelectionBar selection={selection} />}
            <Button size="small" variant="ghost" disabled={history.loading} onClick={() => void history.reload()}>{t('actions.refresh')}</Button>
          </div>
        </div>
        {history.error && <p className="ui-error ui-message history-error" role="alert">{history.error}</p>}
        <SelectionRefusals selection={selection} trials={history.trials} />
        {count
          ? <JobTiles trials={history.trials} selection={selection} />
          : history.loading
            ? <p className="ui-description history-loading" role="status">{t('home.loading')}</p>
            : <div className="trial-history"><EmptyState title={t('home.empty')} description={t('home.emptyDescription')} /></div>}
      </section>
    </main>
    <RecentModels trials={history.trials} loading={history.loading} />
  </Screen>
}
