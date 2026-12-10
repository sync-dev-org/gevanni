import { useEffect, useState } from 'react'
import type { TFunction } from 'i18next'
import { useTranslation } from 'react-i18next'

// The current time, read again each second while `ticking`.
function useNow(ticking: boolean) {
  const [now, setNow] = useState(() => Date.now())
  useEffect(() => {
    if (!ticking) return
    const timer = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(timer)
  }, [ticking])
  return now
}

function elapsedText(milliseconds: number, t: TFunction<'playground'>) {
  const total = Math.max(0, Math.floor(milliseconds / 1000))
  const hours = Math.floor(total / 3600)
  const minutes = Math.floor(total / 60) % 60
  const seconds = total % 60
  if (hours) return t('trial.elapsedHours', { hours, minutes })
  return minutes ? t('trial.elapsedMinutes', { minutes, seconds }) : t('trial.elapsedSeconds', { seconds })
}

// How long it has been since `start`, in the display language and counted each second, such as "2 min 10 s". Empty
// when the start is unknown.
export function useElapsed(start?: string | null) {
  const { t } = useTranslation('playground')
  const from = start ? Date.parse(start) : NaN
  const now = useNow(Number.isFinite(from))
  return Number.isFinite(from) ? elapsedText(now - from, t) : ''
}
