import { act, renderHook } from '@testing-library/react'
import { afterEach, expect, it, vi } from 'vitest'
import { useMediaQuery } from './use-media-query'

afterEach(() => vi.unstubAllGlobals())

it('replaces the subscription when the query changes', () => {
  const small = Object.assign(new EventTarget(), { matches: true })
  const large = Object.assign(new EventTarget(), { matches: false })
  const remove = vi.spyOn(small, 'removeEventListener')
  vi.stubGlobal('matchMedia', (query: string) => query === 'small' ? small : large)
  const { result, rerender } = renderHook((query: string) => useMediaQuery(query), {
    initialProps: 'small',
  })
  expect(result.current).toBe(true)
  rerender('large')
  expect(remove).toHaveBeenCalledWith('change', expect.any(Function))
  expect(result.current).toBe(false)
  act(() => {
    large.matches = true
    large.dispatchEvent(new Event('change'))
  })
  expect(result.current).toBe(true)
})
