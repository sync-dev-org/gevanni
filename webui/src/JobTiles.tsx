import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { thumbnailUrl } from './api'
import { useSchema } from './catalog'
import { useElapsed } from './elapsed'
import { useFailureReason } from './Failure'
import { formatDateTime } from './i18n/format'
import { Selectable, type Selection } from './HistorySelection'
import { ModelName } from './ModelName'
import { promptOf, sentPrompt } from './prompt'
import { jobPath } from './routes'
import { GENERATING, statusTone, useStatusLabel } from './status'
import type { Artifact, Trial } from './types'
import { StatusBadge } from './ui/Display'
import { Icon, type IconName } from './ui/Icon'
import { Progress } from './ui/Progress'

type Kind = { label: 'kind.video' | 'kind.audio' | 'kind.json' | 'kind.image' | 'kind.file'; icon: IconName }
function kindOf(mime: string | null): Kind {
  const type = mime ?? ''
  if (type.startsWith('video/')) return { label: 'kind.video', icon: 'play' }
  if (type.startsWith('audio/')) return { label: 'kind.audio', icon: 'audio' }
  if (type.includes('json')) return { label: 'kind.json', icon: 'file' }
  if (type.startsWith('image/')) return { label: 'kind.image', icon: 'image' }
  return { label: 'kind.file', icon: 'file' }
}

// The most reduced images a tile shows at once, in a two-by-two grid.
const SHOWN_OUTPUTS = 4
// The lines of the prompt a tile shows.
const PROMPT_LINES = 2

// A stored artifact of the job and the number of its task, which together address its reduced image.
type Output = { task: number; artifact: Artifact }
const pictured = ({ artifact }: Output) => /^(image|video)\//.test(artifact.mime_type ?? '')

function KindMark({ kind }: { kind: Kind }) {
  const { t } = useTranslation('playground')
  return <span className="job-kind"><Icon name={kind.icon} width="24" height="24" /><span>{t(kind.label)}</span></span>
}

// The service's reduced image of an image or video artifact (SP-GEVANNI-141), never the artifact itself; the result page
// shows the original. When the service returns no reduced image, the artifact's kind takes its place.
function Preview({ job, output }: { job: string; output: Output }) {
  const [failed, setFailed] = useState(false)
  if (failed) return <span className="job-cell job-cell-kind"><KindMark kind={kindOf(output.artifact.mime_type)} /></span>
  return <img className="job-cell" src={thumbnailUrl(job, output.task, output.artifact.number)} alt="" loading="lazy" decoding="async" onError={() => setFailed(true)} />
}

// What the job made: the reduced images of up to four of its image and video artifacts, or the kinds of its other
// artifacts. A finished job that made nothing and gave no reason says so.
function Outputs({ trial, outputs, quiet }: { trial: Trial; outputs: Output[]; quiet: boolean }) {
  const { t } = useTranslation('playground')
  const shown = outputs.filter(pictured).slice(0, SHOWN_OUTPUTS)
  if (shown.length) return <span className="job-cells" data-count={shown.length}>
    {shown.map(output => <Preview key={`${output.task}/${output.artifact.number}/${output.artifact.digest}`} job={trial.id} output={output} />)}
  </span>
  const kinds = [...new Map(outputs.map(({ artifact }) => kindOf(artifact.mime_type)).map(kind => [kind.label, kind])).values()]
  if (kinds.length) return <span className="job-kinds">{kinds.map(kind => <KindMark key={kind.label} kind={kind} />)}</span>
  return quiet ? null : <span className="job-kind">{t('tiles.noOutput')}</span>
}

// When a processing job's tile starts counting its time: the earliest start among the latest attempts of the tasks the
// service is generating, as the result page counts each of those tasks' time from its latest attempt. None while no
// such task has begun an attempt.
function generatingSince(trial: Trial) {
  const starts = trial.tasks.filter(task => GENERATING.includes(task.status)).map(task => Date.parse(task.attempts?.at(-1)?.started_at ?? '')).filter(Number.isFinite)
  return starts.length ? new Date(Math.min(...starts)).toISOString() : null
}

// One job of the history: what it made, its state while it is not completed, its prompt, its model and when the
// service accepted it (SP-GEVANNI-128).
function JobTile({ trial }: { trial: Trial }) {
  const { t } = useTranslation('playground')
  const statusLabel = useStatusLabel()
  const failureReason = useFailureReason()
  const model = trial.job?.app_id ?? trial.model ?? ''
  // A job that sent no prompt of its own shows its model's main text field, which the model's schema names.
  const schema = useSchema(sentPrompt(trial.job) ? null : trial.provider, model)
  const prompt = promptOf(trial.job, schema).trim().split(/\r?\n/).slice(0, PROMPT_LINES).join('\n')
  const running = trial.status === 'running'
  const elapsed = useElapsed(running ? generatingSince(trial) : null)
  const failure = trial.tasks.find(task => task.error)?.error
  const reason = failure ? failureReason(failure) : ''
  const outputs = trial.tasks.flatMap(task => task.artifacts.filter((item): item is Artifact => 'digest' in item).map(artifact => ({ task: task.number, artifact })))
  return <Link className="job-tile" to={jobPath(trial.id)} data-trial-id={trial.id}>
    <span className="job-thumb" data-pictured={outputs.some(pictured) || undefined}>
      <Outputs trial={trial} outputs={outputs} quiet={running || reason !== ''} />
      {trial.status !== 'completed' && <span className="job-state">
        <StatusBadge tone={statusTone(trial.status)}>{statusLabel(trial.status)}</StatusBadge>
        {elapsed && <span className="job-note job-elapsed">{elapsed}</span>}
        {reason && <span className="job-note job-reason"><span>{reason}</span></span>}
      </span>}
      {outputs.length > 1 && <span className="job-count"><span aria-hidden="true">{outputs.length}</span><span className="sr-only">{t('tiles.outputs', { count: outputs.length })}</span></span>}
      {running && <Progress className="job-progress" label={t('trial.generating')} valueText={elapsed ? t('trial.generatingFor', { elapsed }) : t('trial.generating')} />}
    </span>
    <span className="job-caption">
      {prompt && <span className="job-prompt">{prompt}</span>}
      <span className="job-facts"><ModelName id={model} />{trial.accepted_at && <time dateTime={trial.accepted_at}>{formatDateTime(trial.accepted_at)}</time>}</span>
    </span>
  </Link>
}

// Every job across providers and models, newest first, each opening its result page (SP-GEVANNI-128).
export function JobTiles({ trials, selection }: { trials: Trial[]; selection?: Selection }) {
  return <ul className="job-grid">
    {trials.map(trial => <li key={trial.id}><Selectable selection={selection} trial={trial}><JobTile trial={trial} /></Selectable></li>)}
  </ul>
}
