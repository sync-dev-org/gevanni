import { cleanup } from '@testing-library/react'
import { afterEach, beforeEach, expect } from 'vitest'
import { setDisplayLanguage } from './i18n'
import { missingKeys, removeTestLanguages } from './testI18n'

// Each test starts in English, including tests that follow a language switch, and may not ask the dictionaries for a
// key they lack (SP-GEVANNI-132).
beforeEach(async () => {
  missingKeys.length = 0
  await setDisplayLanguage('en')
})
afterEach(async () => {
  cleanup()
  removeTestLanguages()
  await setDisplayLanguage('en')
  expect(missingKeys, 'keys missing from the dictionaries').toEqual([])
})

window.matchMedia = (query: string) => ({
  matches: false, media: query, onchange: null,
  addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {},
  dispatchEvent: () => false,
})
globalThis.ResizeObserver = class {
  observe() {} unobserve() {} disconnect() {}
}
HTMLElement.prototype.scrollIntoView = () => {}
// jsdom makes no object URLs; the form makes one to show an image chosen for upload.
URL.createObjectURL ??= () => 'blob:jsdom'
URL.revokeObjectURL ??= () => {}
window.scrollTo = () => {}
