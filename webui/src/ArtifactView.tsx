import { useEffect, useState } from 'react'
import { useTranslation } from 'react-i18next'
import type { Artifact } from './types'
import { errorMessage } from './api'
import { downloadBlob } from './download'
import { Button } from './ui/Button'
import { Icon } from './ui/Icon'

export function ArtifactView({ artifact }: { artifact: Artifact }) {
  const { t } = useTranslation('playground')
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [downloading, setDownloading] = useState(false)
  const url = artifact.url
  const mime = artifact.mime_type ?? 'application/octet-stream'
  const filename = artifact.filename ?? `${artifact.digest.slice(7, 19)}-${artifact.number}${artifact.extension_hint ? '.' + artifact.extension_hint.replace(/^\./, '') : ''}`
  const json = mime.includes('json')
  const kind = mime.startsWith('image/') ? 'image' : mime.startsWith('video/') ? 'video' : mime.startsWith('audio/') ? 'audio' : json ? 'json' : 'file'

  useEffect(() => {
    if (!json) return
    const controller = new AbortController()
    void fetch(url, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error(t('artifact.loadFailed', { filename, status: response.status }))
      const value = await response.text()
      if (!controller.signal.aborted) setText(value)
    }).catch(error => { if (!controller.signal.aborted) setError(errorMessage(error)) })
    return () => controller.abort()
    // A language change re-renders the text without reading the file again.
  }, [url, json, filename])

  async function download() {
    setDownloading(true)
    setError('')
    try {
      const response = await fetch(url, { method: 'GET' })
      if (!response.ok) throw new Error(t('artifact.downloadFailed', { status: response.status }))
      downloadBlob(await response.blob(), filename)
    } catch (error) { setError(errorMessage(error)) }
    finally { setDownloading(false) }
  }

  return <figure className="artifact" data-kind={kind}>
    {mime.startsWith('image/') && <img src={url} alt={filename} loading="lazy" />}
    {mime.startsWith('video/') && <video controls src={url} preload="metadata" aria-label={filename} />}
    {mime.startsWith('audio/') && <audio controls src={url} preload="metadata" aria-label={filename} />}
    {json && <pre className="artifact-json">{text || t('artifact.loadingJson')}</pre>}
    <figcaption><span className="artifact-name" title={artifact.digest}>{filename}</span><Button size="small" variant="ghost" disabled={downloading} onClick={() => void download()} aria-label={t('artifact.downloadNamed', { filename })}><Icon name="download" />{downloading ? t('artifact.downloading') : t('artifact.download')}</Button></figcaption>
    {error && <p className="ui-error" role="alert">{error}</p>}
  </figure>
}
