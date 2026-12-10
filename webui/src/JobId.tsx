import { useTranslation } from 'react-i18next'

// A job's ID as the breadcrumb and the job's slate show it: its first eight characters, with the whole ID in the title.
export function JobId({ id, className }: { id: string; className?: string }) {
  const { t } = useTranslation('playground')
  return <span className={className} title={id}>{t('job.shortId', { id: id.slice(0, 8) })}</span>
}
