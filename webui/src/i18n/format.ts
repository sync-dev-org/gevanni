import { getDisplayLanguage } from '.'

// Dates and times in the display language, with filmstrip's date and date-time shapes. A trial's time keeps seconds,
// so jobs sent within the same minute stay apart.
const date: Intl.DateTimeFormatOptions = { year: 'numeric', month: 'short', day: 'numeric' }
const shapes = {
  date,
  dateTime: { ...date, hour: 'numeric', minute: '2-digit' },
  time: { hour: 'numeric', minute: '2-digit', second: '2-digit' },
} satisfies Record<string, Intl.DateTimeFormatOptions>

const formatters = new Map<string, Intl.DateTimeFormat>()
function format(shape: keyof typeof shapes, value: string | number | Date) {
  const locale = getDisplayLanguage()
  const key = `${locale} ${shape}`
  let formatter = formatters.get(key)
  if (!formatter) formatters.set(key, formatter = new Intl.DateTimeFormat(locale, shapes[shape]))
  return formatter.format(new Date(value))
}

export const formatDate = (value: string | number | Date) => format('date', value)
export const formatDateTime = (value: string | number | Date) => format('dateTime', value)
export const formatTime = (value: string | number | Date) => format('time', value)
