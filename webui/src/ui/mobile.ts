import { useEffect, useState } from 'react'

// The same boundary as filmstrip's useMobile and the single CSS media boundary: width < 700px.
export function isMobile() { return window.innerWidth < 700 }

// filmstrip's useMobile: whether the window is narrow, following it as it is resized.
export function useMobile() {
  const [mobile, setMobile] = useState(isMobile)
  useEffect(() => {
    const resize = () => setMobile(isMobile())
    window.addEventListener('resize', resize)
    return () => window.removeEventListener('resize', resize)
  }, [])
  return mobile
}
