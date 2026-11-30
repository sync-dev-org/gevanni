import { Collapsible } from '@base-ui/react/collapsible'
import { ArtifactView } from './ArtifactView'
import { exportJob } from './download'
import type { Failure, Trial } from './types'
import { Button } from './ui/Button'

const statusLabels: Record<string, string> = {
  running: '処理中', completed: '完了', partial_failure: '一部失敗', failed: '失敗', interrupted: '中断',
  cancelled: '取り消し済み', not_submitted: '未送信', finished: '終了', rejected: '拒否', incomplete: '未完了',
}
function statusLabel(status: string) { return statusLabels[status] ?? status }

function FailureMessage({ error }: { error?: Failure | null }) {
  if (!error) return null
  return <div className="ui-error">{error.message ?? error.type}{error.issues?.map((issue, index) => <p key={index}>{issue.location?.join('.')}: {issue.message}</p>)}</div>
}

type Props = {
  trials: Trial[]
  busy: string[]
  loading: boolean
  onRestore: (trial: Trial) => void
  onAction: (id: string, operation: 'cancel' | 'fetch' | 'delete') => void
}

export function TrialHistory({ trials, busy, loading, onRestore, onAction }: Props) {
  return <div className="trial-history" aria-busy={loading}>
    {!trials.length && <div className="empty-history"><div className="empty-frame" aria-hidden>◇</div><h3>{loading ? '試行を読み込んでいます' : '最初の生成を試す'}</h3><p>左の form で model と parameter を選んで生成すると、ここに結果が並びます。</p></div>}
    {trials.map(trial => <TrialCard key={trial.id} trial={trial} busy={busy.includes(trial.id)} onRestore={() => onRestore(trial)} onAction={operation => onAction(trial.id, operation)} />)}
  </div>
}

function TrialCard({ trial, busy, onRestore, onAction }: { trial: Trial; busy: boolean; onRestore: () => void; onAction: (operation: 'cancel' | 'fetch' | 'delete') => void }) {
  const model = trial.job?.app_id ?? trial.model
  return <article className="trial" data-trial-id={trial.id} aria-label={`${model} ${trial.id}`}>
    <header className="trial-header"><div><p className="trial-provider">{trial.provider}</p><h3>{model}</h3></div><span className="trial-status" data-status={trial.status}>{statusLabel(trial.status)}</span></header>
    <div className="trial-meta"><time dateTime={trial.accepted_at ?? undefined}>{trial.accepted_at ? new Date(trial.accepted_at).toLocaleString() : '時刻不明'}</time><span className="trial-id">{trial.id}</span></div>
    {trial.status === 'interrupted' && <p className="ui-notice">service の再起動などで処理が中断しました。「生成を取得」で記録済みの生成を取得できます。</p>}
    <FailureMessage error={trial.error} />
    <div className="trial-results">{trial.generations.map((generation, index) => <section className="generation" key={`${generation.iteration}-${generation.cell}-${index}`} aria-label={`Generation ${index + 1}`}>
      <div className="generation-heading"><span>{generation.cell !== null ? `Cell ${generation.cell}` : `生成 ${generation.iteration ?? index + 1}`}</span><span>{generation.skipped ? '保存済み' : generation.result?.status ? statusLabel(generation.result.status) : generation.status ? statusLabel(generation.status) : generation.finished ? '終了' : '待機中'}</span></div>
      <FailureMessage error={generation.error} /><FailureMessage error={generation.cancellation?.error} />
      {generation.cancellation?.result && <p className="ui-description">取り消しの結果: {statusLabel(generation.cancellation.result.status)}</p>}
      {generation.result?.artifacts.map(artifact => <ArtifactView key={artifact.path} artifact={artifact} />)}
      {generation.result?.receipt && <div className="generation-receipt"><p>出力先: {generation.result.receipt.destination}</p>{generation.result.receipt.path && <ArtifactView artifact={{ path: generation.result.receipt.path, mime_type: 'application/json' }} />}</div>}
      {generation.helper_warnings?.map((warning, index) => <p className="ui-warning" key={index}>{warning.path}: {warning.message}</p>)}
    </section>)}</div>
    {trial.job && <Collapsible.Root className="trial-settings"><Collapsible.Trigger render={<Button variant="ghost" />}>送った設定</Collapsible.Trigger><Collapsible.Panel><pre>{JSON.stringify(trial.job, null, 2)}</pre></Collapsible.Panel></Collapsible.Root>}
    <footer className="trial-actions"><Button disabled={!trial.job || busy} onClick={onRestore}>form に戻す</Button><Button disabled={!trial.job || busy} variant="ghost" onClick={() => trial.job && exportJob(trial.job)}>JSON に書き出す</Button>{trial.status === 'interrupted' && <Button disabled={busy} onClick={() => onAction('fetch')}>生成を取得</Button>}<Button disabled={busy} variant="ghost" onClick={() => onAction('cancel')}>取り消す</Button><Button disabled={busy} variant="ghost" onClick={() => onAction('delete')}>一覧から消す</Button></footer>
  </article>
}
