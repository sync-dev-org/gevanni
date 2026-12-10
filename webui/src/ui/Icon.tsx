import type { SVGProps } from 'react'

// The same drawing as filmstrip's shared Icon, limited to the icons the Playground uses.
const paths = {
  plus: 'M12 5v14M5 12h14', check: 'm5 12 4 4L19 6', chevronDown: 'm6 9 6 6 6-6',
  upload: 'M12 16V3m-5 5 5-5 5 5M4 15v6h16v-6', download: 'M12 3v13m-5-5 5 5 5-5M4 17v4h16v-4',
  image: 'M3 3h18v18H3ZM3 17l6-6 4 4 3-3 5 5M8 7h.01',
  play: 'm9 5 11 7-11 7Z', file: 'M6 3h8l5 5v13H6ZM14 3v6h5M9 13h7M9 17h7', search: 'm21 21-5-5M18 10a8 8 0 1 1-16 0 8 8 0 0 1 16 0Z',
  arrowLeft: 'm12 5-7 7 7 7M5 12h14', chevronRight: 'm9 6 6 6-6 6', warning: 'm12 3 10 18H2L12 3Zm0 5v6m0 3h.01',
  menu: 'M4 6h16M4 12h16M4 18h16', more: 'M5 12h.01M12 12h.01M19 12h.01', close: 'm6 6 12 12M18 6 6 18', list: 'M9 6h11M9 12h11M9 18h11M4 6h1M4 12h1M4 18h1',
  settings: 'M4 7h16M4 17h16M8 4v6M16 14v6',
  // gevanni's own: filmstrip has no icons for audio, a home screen or a note that opens.
  audio: 'M4 10v4M8 7v10M12 4v16M16 8v8M20 11v2', home: 'M3 11 12 4l9 7M5 9.5V20h5v-6h4v6h5V9.5',
  info: 'M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18ZM12 11v5M12 7.5h.01',
} as const
export type IconName = keyof typeof paths
export function Icon({ name, ...props }: SVGProps<SVGSVGElement> & { name: IconName }) {
  return <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false" {...props}><path d={paths[name]} /></svg>
}
