import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

afterEach(cleanup)

window.matchMedia = (query: string) => ({
  matches: false, media: query, onchange: null,
  addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {},
  dispatchEvent: () => false,
})
globalThis.ResizeObserver = class {
  observe() {} unobserve() {} disconnect() {}
}
HTMLElement.prototype.scrollIntoView = () => {}
