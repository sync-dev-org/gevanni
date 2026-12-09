import { useEffect, useId, useState } from 'react'
import { Collapsible } from '@base-ui/react/collapsible'
import { useTranslation } from 'react-i18next'
import { Link, useLocation, useNavigationType, useSearchParams } from 'react-router'
import { useCatalog } from './catalog'
import { CredentialsBadge, CredentialsMark } from './Credentials'
import { formatDateTime } from './i18n/format'
import { ModelName } from './ModelName'
import { modelFilterSearch, modelPath, readModelFilter, type ModelFilter } from './routes'
import { Screen } from './Screen'
import { byLatestUse, usageKey, useModelUsage, type ModelUsage } from './usage'
import { Icon } from './ui/Icon'

// Every word of the query must appear in the provider name or the model ID, so "fal edit" finds fal's edit models.
function matches(words: string[], provider: string, model: string) {
  const text = `${provider} ${model}`.toLowerCase()
  return words.every(word => text.includes(word))
}

// The filter is kept as typed and written to the URL in place, so reloading the screen and the browser's back to it
// show the same models. The router applies URL changes in a transition, which a field cannot wait for while typing.
function useModelFilter() {
  const [, setParams] = useSearchParams()
  const { search } = useLocation()
  const type = useNavigationType()
  const [filter, setFilter] = useState(() => readModelFilter(search))
  // A move to this URL from elsewhere, such as the menu's Models while a search is shown, starts from its filter.
  useEffect(() => { if (type !== 'REPLACE') setFilter(readModelFilter(search)) }, [search, type])
  function change(next: ModelFilter) {
    setFilter(next)
    setParams(modelFilterSearch(next), { replace: true })
  }
  return [filter, change] as const
}

// `/models`: search over every provider's models, chips that narrow them to providers, and the models grouped by
// provider, most recently used first (SP-GEVANNI-135).
export function ModelsPage() {
  const { t } = useTranslation('playground')
  const { providers, models, error, loadModels, credentials } = useCatalog()
  const { usage, error: usageError } = useModelUsage()
  const [filter, setFilter] = useModelFilter()
  const [opened, setOpened] = useState<string[]>([])
  const searchId = useId()
  useEffect(() => { providers?.forEach(loadModels) }, [providers, loadModels])

  const words = filter.query.toLowerCase().split(/\s+/).filter(Boolean)
  const filtering = words.length > 0 || filter.providers.length > 0
  const used = (provider: string, model: string) => usage?.get(usageKey(provider, model))
  // A provider's place follows its most recently used model in the history, before its own model list arrives.
  const latest = (provider: string) => [...(usage?.values() ?? [])].filter(entry => entry.provider === provider).sort(byLatestUse)[0]
  const groups = (providers ?? []).map(provider => {
    const all = models[provider]
    const rows = (all ?? []).map(model => ({ model, usage: used(provider, model) })).sort((a, b) => byLatestUse(a.usage, b.usage))
    const found = rows.filter(row => (!filter.providers.length || filter.providers.includes(provider)) && matches(words, provider, row.model))
    return { provider, all, found, latest: latest(provider) }
  }).sort((a, b) => byLatestUse(a.latest, b.latest))
  const shown = filtering ? groups.filter(group => group.found.length) : groups
  const ready = Boolean(providers) && (usage !== null || Boolean(usageError))
  const loaded = ready && groups.every(group => group.all !== undefined)
  const total = groups.reduce((sum, group) => sum + (group.all?.length ?? 0), 0)

  function toggle(provider: string) {
    const chosen = filter.providers.includes(provider) ? filter.providers.filter(item => item !== provider) : [...filter.providers, provider]
    setFilter({ ...filter, providers: (providers ?? []).filter(item => chosen.includes(item)) })
  }

  return <Screen title={t('models.title')} crumbs={[{ label: t('models.title') }]}>
    <main className="history-panel models-page" aria-labelledby="models-heading">
      <div className="history-heading">
        <h1 id="models-heading">{t('models.title')}{' '}{loaded && <span className="history-count">{total}</span>}</h1>
      </div>
      <div className="models-filters">
        <label className="sr-only" htmlFor={searchId}>{t('models.search')}</label>
        <span className="model-search-field">
          <Icon name="search" />
          <input id={searchId} className="ui-input" type="search" value={filter.query} placeholder={t('models.searchPlaceholder')} autoComplete="off" spellCheck={false} onChange={event => setFilter({ ...filter, query: event.target.value })} />
        </span>
        {providers && <div className="provider-chips" role="group" aria-label={t('models.providers')}>
          {providers.map(provider => <button key={provider} type="button" className="provider-chip" aria-pressed={filter.providers.includes(provider)} onClick={() => toggle(provider)}>{provider}</button>)}
        </div>}
      </div>
      <section className="model-groups" aria-label={t('models.groups')}>
        {(error || usageError) && <p className="ui-error ui-message" role="alert">{error || usageError}</p>}
        {!ready && !error && <p className="ui-description" role="status">{t('models.loading')}</p>}
        {ready && shown.map(({ provider, all, found }) => <ModelGroup key={provider} provider={provider} all={all} rows={found}
          open={filtering || opened.includes(provider)} filtering={filtering} lacksCredentials={credentials(provider) === 'missing'}
          onOpenChange={next => setOpened(previous => next ? [...previous, provider] : previous.filter(item => item !== provider))} />)}
        {filtering && loaded && !shown.length && <p className="ui-description model-none">{t('models.noMatch')}</p>}
      </section>
    </main>
  </Screen>
}

type GroupProps = {
  provider: string
  all: string[] | undefined
  rows: { model: string; usage?: ModelUsage }[]
  open: boolean
  filtering: boolean
  lacksCredentials: boolean
  onOpenChange: (open: boolean) => void
}

// One provider's models. Groups start closed; while a search or a chip narrows the list, the groups with a match stay
// open. The group's heading says once when the service lacks its credentials; each row marks it quietly.
function ModelGroup({ provider, all, rows, open, filtering, lacksCredentials, onOpenChange }: GroupProps) {
  const { t } = useTranslation('playground')
  return <Collapsible.Root className="model-group" open={open} onOpenChange={onOpenChange}>
    <h3><Collapsible.Trigger className="model-group-trigger" disabled={filtering}>
      <Icon name="chevronRight" />
      <span className="model-group-name">{provider}</span>
      {lacksCredentials && <CredentialsBadge provider={provider} />}
      <span className="model-group-count">{all === undefined ? '…' : filtering ? `${rows.length} / ${all.length}` : all.length}</span>
    </Collapsible.Trigger></h3>
    <Collapsible.Panel className="model-group-panel">
      {all === undefined
        ? <p className="ui-description" role="status">{t('models.loading')}</p>
        : <ul className="model-rows">{rows.map(({ model, usage }) => <li key={model}>
          <Link className="model-row" to={modelPath(provider, model)} data-credentials={lacksCredentials ? 'missing' : undefined}>
            <span className="model-row-name"><ModelName id={model} />{lacksCredentials && <CredentialsMark provider={provider} />}</span>
            <span className="model-row-provider">{provider}</span>
            <span className="model-row-jobs">{t('models.jobs', { count: usage?.jobs ?? 0 })}</span>
            <span className="model-row-used">{usage?.lastUsed
              ? <><span className="sr-only">{t('models.lastUsed')} </span><time dateTime={usage.lastUsed}>{formatDateTime(usage.lastUsed)}</time></>
              : t('models.neverUsed')}</span>
          </Link>
        </li>)}</ul>}
    </Collapsible.Panel>
  </Collapsible.Root>
}
