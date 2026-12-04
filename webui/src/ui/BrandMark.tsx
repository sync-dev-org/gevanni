import { useId } from 'react'

// gevanni's mark: a loop of repeated trials, left open and closed by the generated result, which also reads as a G.
// It shares filmstrip's teal-to-orange colors and stroke weight, not its tilted frame.
export function BrandMark() {
  const gradient = `gevanni-mark${useId().replace(/[^a-zA-Z0-9_-]/g, '')}`
  return <svg className="brand-mark" viewBox="0 0 24 24" fill="none" aria-hidden="true" focusable="false">
    <defs>
      <linearGradient id={gradient} gradientUnits="userSpaceOnUse" x1="3" y1="20" x2="21" y2="5">
        <stop offset="0" style={{ stopColor: 'var(--aux)' }} />
        <stop offset="1" style={{ stopColor: 'var(--accent)' }} />
      </linearGradient>
    </defs>
    <path d="M18.13 6.86A8 8 0 1 0 18.55 16.59" stroke={`url(#${gradient})`} strokeWidth="3.4" strokeLinecap="round" />
    <circle cx="17" cy="11.6" r="2.4" style={{ fill: 'var(--accent)' }} />
  </svg>
}
