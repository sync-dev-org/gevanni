import { useState } from 'react'
import { useTranslation } from 'react-i18next'
import { Link } from 'react-router'
import { thumbnailUrl } from './api'
import { formatDateTime } from './i18n/format'
import { Selectable, type Selection } from './HistorySelection'
import { ModelName } from './ModelName'
import { jobPath } from './routes'
import { statusTone, useStatusLabel } from './status'
import type { Artifact, Trial } from './types'
import { StatusBadge } from './ui/Display'
import { Icon, type IconName } from './ui/Icon'

type Kind = { label: 'kind.video' | 'kind.audio' | 'kind.json' | 'kind.image' | 'kind.file'; icon: IconName }
function kindOf(mime: string | null): Kind {
  const type = mime ?? ''
  if (type.startsWith('video/')) return { label: 'kind.video', icon: 'play' }
  if (type.startsWith('audio/')) return { label: 'kind.audio', icon: 'audio' }
  if (type.includes('json')) return { label: 'kind.json', icon: 'file' }
  if (type.startsWith('image/')) return { label: 'kind.image', icon: 'image' }
  return { label: 'kind.file', icon: 'file' }
}

// A tile loads only the reduced JPEG the service makes of the job's first image artifact (SP-GEVANNI-141), never the
// artifact itself; the result page shows the original. When the reduced image does not load, the tile shows that the
// output is an image and the job's state, as it does for other kinds and for jobs without artifacts.
function Thumbnail({ trial }: { trial: Trial }) {
  const { t } = useTranslation('playground')
  const statusLabel = useStatusLabel()
  // The reduced image that did not load, so that a new image of the job, once it arrives, is tried again.
  const [failed, setFailed] = useState<string | null>(null)
  const artifacts = trial.tasks.flatMap(task => task.artifacts.filter((item): item is Artifact => 'digest' in item).map(artifact => ({ task: task.number, artifact })))
  const image = artifacts.find(item => item.artifact.mime_type?.startsWith('image/'))
  const thumbnail = image ? thumbnailUrl(trial.id, image.task, image.artifact.number) : null
  const shown = thumbnail !== failed ? thumbnail : null
  const subject = image ?? artifacts[0]
  const kind = subject ? kindOf(subject.artifact.mime_type) : null
  return <div className="job-thumb" data-kind={shown ? 'image' : kind ? 'other' : 'none'} data-status={trial.status}>
    {shown
      ? <img src={shown} alt="" loading="lazy" decoding="async" onError={() => setFailed(shown)} />
      : kind
        ? <span className="job-thumb-kind"><Icon name={kind.icon} width="28" height="28" /><span>{t(kind.label)}</span></span>
        : trial.status !== 'running' && <span className="job-thumb-kind job-thumb-empty">{t('tiles.noOutput')}</span>}
    <StatusBadge tone={statusTone(trial.status)}>{statusLabel(trial.status)}</StatusBadge>
    {artifacts.length > 1 && <span className="job-thumb-count">{t('tiles.outputs', { count: artifacts.length })}</span>}
  </div>
}

// Every job across providers and models, newest first, each opening its result page (SP-GEVANNI-128).
export function JobTiles({ trials, selection }: { trials: Trial[]; selection?: Selection }) {
  return <ul className="job-grid">
    {trials.map(trial => {
      const model = trial.job?.app_id ?? trial.model ?? ''
      return <li key={trial.id}>
        <Selectable selection={selection} trial={trial}><Link className="job-tile" to={jobPath(trial.id)} data-trial-id={trial.id}>
          <Thumbnail trial={trial} />
          <span className="job-meta">
            <strong><ModelName id={model} /></strong>
            <span className="job-facts"><span>{trial.provider}</span>{trial.accepted_at && <time dateTime={trial.accepted_at}>{formatDateTime(trial.accepted_at)}</time>}</span>
          </span>
        </Link></Selectable>
      </li>
    })}
  </ul>
}
