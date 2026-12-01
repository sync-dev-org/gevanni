import { useEffect, useRef, useState } from 'react'
import type { ErrorSchema, RJSFSchema } from '@rjsf/utils'
import { ApiError, errorMessage, post, request } from './api'
import { SchemaForm } from './SchemaForm'
import { TrialHistory } from './TrialHistory'
import { useTrials } from './useTrials'
import { exportJob } from './download'
import { Button } from './ui/Button'
import { Select, TextField } from './ui/Controls'
import type { Issue, Job, Trial } from './types'

const initialJob: Job = { app_id: '', parameters: {}, iterations: 1, max_concurrency: 8 }

// Pydantic locations can include union branch names, while rjsf error paths follow only the data.
function parameterErrors(issues: Issue[], schema: RJSFSchema, parameters: Job['parameters']) {
  const errors: ErrorSchema = {}
  for (const issue of issues) {
    const location = [...(issue.location ?? [])]
    if (location[0] === 'parameters') location.shift()
    const name = location.shift()
    if (typeof name !== 'string' || !(name in (schema.properties ?? {}))) continue
    let target = errors[name] ??= {}
    let data: unknown = parameters[name]
    for (const part of location) {
      if (data !== null && typeof data === 'object' && part in data) {
        target = target[String(part)] ??= {}
        data = (data as Record<string, unknown>)[part]
      }
    }
    ;(target.__errors ??= []).push(issue.message)
  }
  return errors
}

export function App() {
  const [providers, setProviders] = useState<string[]>([])
  const [models, setModels] = useState<string[]>([])
  const [provider, setProvider] = useState('')
  const [job, setJob] = useState<Job>(initialJob)
  const [schema, setSchema] = useState<RJSFSchema>()
  const [issues, setIssues] = useState<Issue[]>([])
  const [error, setError] = useState('')
  const [sending, setSending] = useState(false)
  const [uploadingId, setUploadingId] = useState<string | null>(null)
  const [notice, setNotice] = useState('')
  const [matrixText, setMatrixText] = useState('')
  const [matrixError, setMatrixError] = useState('')
  const editor = useRef<HTMLFormElement>(null)
  const history = useTrials()
  const busy = sending || uploadingId !== null

  useEffect(() => {
    const controller = new AbortController()
    void request<{ providers: string[] }>('/api/providers', { signal: controller.signal }).then(result => {
      if (!controller.signal.aborted) { setProviders(result.providers); setProvider(previous => previous || result.providers[0] || '') }
    }).catch(error => { if (!controller.signal.aborted) setError(errorMessage(error)) })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!provider) return
    const controller = new AbortController()
    setModels([])
    void request<{ models: string[] }>(`/api/providers/${encodeURIComponent(provider)}/models`, { signal: controller.signal }).then(result => {
      if (controller.signal.aborted) return
      setModels(result.models)
      setJob(previous => result.models.includes(previous.app_id) ? previous : { ...previous, app_id: result.models[0] ?? '', parameters: {} })
    }).catch(error => { if (!controller.signal.aborted) setError(errorMessage(error)) })
    return () => controller.abort()
  }, [provider])

  useEffect(() => {
    setSchema(undefined)
    if (!provider || !job.app_id) return
    const controller = new AbortController()
    void request<RJSFSchema>(`/api/providers/${encodeURIComponent(provider)}/schema?model=${encodeURIComponent(job.app_id)}`, { signal: controller.signal }).then(result => {
      if (!controller.signal.aborted) setSchema(result)
    }).catch(error => { if (!controller.signal.aborted) setError(errorMessage(error)) })
    return () => controller.abort()
  }, [provider, job.app_id])

  function clearErrors() { setIssues([]); setError(''); setNotice('') }
  function updateJob(patch: Partial<Job>) { setJob(previous => ({ ...previous, ...patch })); clearErrors() }
  function restore(trial: Trial) {
    if (!trial.job) return
    if (trial.provider !== provider || trial.job.app_id !== job.app_id) setSchema(undefined)
    setProvider(trial.provider)
    setJob(structuredClone(trial.job))
    setMatrixText(trial.job.matrix_axes == null ? '' : JSON.stringify(trial.job.matrix_axes, null, 2))
    setMatrixError('')
    clearErrors()
    setNotice('試行の設定を form に戻しました。')
    editor.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  function updateMatrix(text: string) {
    setMatrixText(text)
    try {
      const matrix = text.trim() ? JSON.parse(text) : undefined
      updateJob({ matrix_axes: matrix })
      setMatrixError('')
    } catch {
      setMatrixError('有効な JSON を入力してください。')
    }
  }

  async function generate() {
    if (!schema || busy || matrixError) return
    setSending(true)
    clearErrors()
    try {
      const base = `/api/providers/${encodeURIComponent(provider)}/jobs`
      await post(`${base}/validate`, job)
      const result = await post<{ id: string; status_url: string }>(base, job)
      setNotice(`生成を受け付けました: ${result.id}`)
      await history.reload(false)
    } catch (error) {
      if (error instanceof ApiError && error.error.issues?.length) setIssues(error.error.issues)
      else setError(errorMessage(error))
    } finally { setSending(false) }
  }
  const jobFieldError = (name: string) => issues.filter(issue => issue.location?.[0] === name).map(issue => issue.message).join('\n') || undefined
  const unplaced = issues.filter(issue => !issue.location?.length || (!['iterations', 'max_concurrency', 'matrix_axes'].includes(String(issue.location[0])) && !(String(issue.location[0] === 'parameters' ? issue.location[1] : issue.location[0]) in (schema?.properties ?? {}))))

  return <div className="playground">
    <header className="app-header"><div className="brand"><span className="brand-mark" aria-hidden>g</span><span>gevanni</span></div><span className="app-title">Playground</span><span className="app-purpose">生成を試して、job を持ち出す</span></header>
    <main className="workspace">
      <aside className="editor-panel"><form ref={editor} aria-label="Job editor" noValidate onSubmit={event => { event.preventDefault(); void generate() }}>
        <div className="panel-heading"><h1>Job を作る</h1><p>model を選び、生成の設定を調整します。</p></div>
        <div className="model-picker"><Select label="Provider" value={provider || null} options={providers.map(value => ({ value, label: value }))} disabled={busy || !providers.length} onValueChange={next => { if (next && next !== provider) { setSchema(undefined); setProvider(next); updateJob({ app_id: '', parameters: {} }) } }} />
          <Select label="Model" value={job.app_id || null} options={models.map(value => ({ value, label: value }))} disabled={busy || !models.length} onValueChange={next => { if (next && next !== job.app_id) { setSchema(undefined); updateJob({ app_id: next, parameters: {} }) } }} /></div>
        <section className="parameter-section" aria-label="Parameters"><h2>Parameter</h2>{schema ? <SchemaForm key={`${provider}:${job.app_id}`} schema={schema} value={job.parameters} disabled={busy} uploadingId={uploadingId} onUploadStateChange={setUploadingId} errors={parameterErrors(issues, schema, job.parameters)} onChange={parameters => updateJob({ parameters })} /> : <p className="ui-description" role="status">{providers.length ? 'model の設定を読み込んでいます…' : 'provider を読み込んでいます…'}</p>}</section>
        <section className="output-section"><h2>実行</h2><div className="field-pair"><TextField label="生成の回数" type="number" min={1} value={job.iterations ?? 1} onValueChange={value => updateJob({ iterations: Number(value) })} error={jobFieldError('iterations')} disabled={busy} /><TextField label="並列数" type="number" min={1} value={job.max_concurrency ?? 8} onValueChange={value => updateJob({ max_concurrency: Number(value) })} error={jobFieldError('max_concurrency')} disabled={busy} /></div><div className="ui-field"><label className="ui-label" htmlFor="matrix-axes">Matrix axes (JSON)</label><textarea id="matrix-axes" className="ui-input" rows={4} value={matrixText} disabled={busy} onChange={event => updateMatrix(event.target.value)} aria-invalid={Boolean(matrixError || jobFieldError('matrix_axes')) || undefined} aria-describedby="matrix-axes-help" /><p id="matrix-axes-help" className="ui-description">parameter の値を掛け合わせる時に指定します。空欄なら生成の回数を使います。</p>{(matrixError || jobFieldError('matrix_axes')) && <p className="ui-error" role="alert">{matrixError || jobFieldError('matrix_axes')}</p>}</div></section>
        {unplaced.length > 0 && <div className="ui-error" role="alert">{unplaced.map((issue, index) => <p key={index}>{issue.location?.join('.')}{issue.location?.length ? ': ' : ''}{issue.message}</p>)}</div>}
        {error && <p className="ui-error" role="alert">{error}</p>}
        {notice && <p className="ui-notice" role="status">{notice}</p>}
        <footer className="editor-actions"><Button disabled={!schema || busy || Boolean(matrixError)} onClick={() => exportJob(job)}>JSON に書き出す</Button><Button type="submit" variant="primary" disabled={!schema || busy || Boolean(matrixError)}>{sending ? '送信しています…' : '生成する'}</Button></footer>
      </form></aside>
      <section className="history-panel" aria-labelledby="history-heading"><div className="history-heading"><div><h2 id="history-heading">試行の履歴 <span className="history-count">{history.trials.length}</span></h2><p>新しい試行から順に、結果と設定を確認できます。</p></div><Button variant="ghost" disabled={history.loading} onClick={() => void history.reload()}>更新</Button></div>
        {history.error && <p className="ui-error" role="alert">{history.error}</p>}
        <TrialHistory trials={history.trials} busy={history.busy} loading={history.loading} onRestore={restore} onAction={(id, action) => void history.action(id, action)} />
      </section>
    </main>
  </div>
}
