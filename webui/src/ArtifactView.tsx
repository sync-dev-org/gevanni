import { useEffect, useState } from 'react'
import type { Artifact } from './types'
import { errorMessage } from './api'
import { downloadBlob } from './download'
import { Button } from './ui/Button'

export function ArtifactView({ artifact }: { artifact: Artifact }) {
  const [text, setText] = useState('')
  const [error, setError] = useState('')
  const [downloading, setDownloading] = useState(false)
  const url = artifact.url
  const mime = artifact.mime_type ?? 'application/octet-stream'
  const filename = artifact.filename ?? `${artifact.digest.slice(7, 19)}-${artifact.number}${artifact.extension_hint ? '.' + artifact.extension_hint.replace(/^\./, '') : ''}`
  const json = mime.includes('json')

  useEffect(() => {
    if (!json) return
    const controller = new AbortController()
    void fetch(url, { signal: controller.signal }).then(async response => {
      if (!response.ok) throw new Error(`Could not load ${filename} (${response.status})`)
      const value = await response.text()
      if (!controller.signal.aborted) setText(value)
    }).catch(error => { if (!controller.signal.aborted) setError(errorMessage(error)) })
    return () => controller.abort()
  }, [url, json, filename])

  async function download() {
    setDownloading(true)
    setError('')
    try {
      const response = await fetch(url, { method: 'GET' })
      if (!response.ok) throw new Error(`Download failed (${response.status})`)
      downloadBlob(await response.blob(), filename)
    } catch (error) { setError(errorMessage(error)) }
    finally { setDownloading(false) }
  }

  return <figure className="artifact">
    {mime.startsWith('image/') && <img src={url} alt={filename} loading="lazy" />}
    {mime.startsWith('video/') && <video controls src={url} preload="metadata" aria-label={filename} />}
    {mime.startsWith('audio/') && <audio controls src={url} preload="metadata" aria-label={filename} />}
    {json && <pre className="artifact-json">{text || 'Loading JSON…'}</pre>}
    <figcaption><span title={artifact.digest}>{filename}</span><Button variant="ghost" disabled={downloading} onClick={() => void download()} aria-label={`Download ${filename}`}>{downloading ? 'Downloading…' : 'Download'}</Button></figcaption>
    {error && <p className="ui-error" role="alert">{error}</p>}
  </figure>
}
