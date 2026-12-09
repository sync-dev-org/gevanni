import { useId, useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link, useNavigate } from 'react-router'
import { useCatalog } from './catalog'
import { CredentialsMark } from './Credentials'
import { formatDateTime } from './i18n/format'
import { ModelName } from './ModelName'
import { modelPath, modelsPath, SCREEN_ROUTES } from './routes'
import type { Trial } from './types'
import { byLatestUse, countUsage, usageKey } from './usage'
import { Icon } from './ui/Icon'

const RECENT_MODELS = 8

// The top page's inspector (SP-GEVANNI-128): a search that opens the Models screen narrowed by its words, and the
// models of the history used most recently, each opening its model page.
export function RecentModels({ trials, loading }: { trials: Trial[]; loading: boolean }) {
  const { t } = useTranslation('playground')
  const navigate = useNavigate()
  const { credentials } = useCatalog()
  const [query, setQuery] = useState('')
  const searchId = useId()
  const recent = [...countUsage(trials).values()].sort(byLatestUse).slice(0, RECENT_MODELS)

  return <aside className="editor-panel models-panel" aria-labelledby="models-panel-heading">
    <header className="editor-heading models-panel-heading">
      <h2 id="models-panel-heading">{t('home.models')}</h2>
      <Link className="all-models" to={SCREEN_ROUTES.models}>{t('home.allModels')}<Icon name="chevronRight" /></Link>
    </header>
    <form className="model-search" role="search" onSubmit={event => { event.preventDefault(); navigate(modelsPath({ query: query.trim(), providers: [] })) }}>
      <label className="sr-only" htmlFor={searchId}>{t('models.search')}</label>
      <span className="model-search-field">
        <Icon name="search" />
        <input id={searchId} className="ui-input" type="search" enterKeyHint="search" value={query} placeholder={t('models.searchPlaceholder')} autoComplete="off" spellCheck={false} onChange={event => setQuery(event.target.value)} />
      </span>
    </form>
    <section className="recent-models" aria-labelledby="recent-heading">
      <h3 id="recent-heading">{t('home.recent')}</h3>
      {recent.length
        ? <ul className="recent-list">{recent.map(({ provider, model, jobs, lastUsed }) => <li key={usageKey(provider, model)}>
          <Link className="recent-model" to={modelPath(provider, model)} data-credentials={credentials(provider) === 'missing' ? 'missing' : undefined}>
            <span className="recent-model-name"><ModelName id={model} />{credentials(provider) === 'missing' && <CredentialsMark provider={provider} />}</span>
            <span className="recent-model-facts">
              <span>{provider}</span>
              <span>{t('models.jobs', { count: jobs })}</span>
              {lastUsed && <time dateTime={lastUsed}>{formatDateTime(lastUsed)}</time>}
            </span>
          </Link>
        </li>)}</ul>
        : <p className="ui-description recent-empty" role={loading ? 'status' : undefined}>{loading ? t('home.loading') : t('home.recentEmpty')}</p>}
    </section>
  </aside>
}
