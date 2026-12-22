import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { ReactNode } from 'react'
import { engines } from '@/components/prod-studio/catalog'
import ProdStudioPage from './page'

vi.mock('@/components/layout/AppShell', () => ({
  AppShell: ({ children }: { children: ReactNode }) => <main>{children}</main>,
}))

afterEach(() => {
  vi.unstubAllGlobals()
})

function signIn(credential = '') {
  fireEvent.change(screen.getByLabelText('studio.credential'), { target: { value: credential } })
  fireEvent.click(screen.getByRole('button', { name: 'studio.connect' }))
}

describe('Studio workspace', () => {
  it('keeps all configured feature IDs and endpoints unique', () => {
    expect(new Set(engines.map(engine => engine.id)).size).toBe(80)
    expect(new Set(engines.map(engine => engine.route)).size).toBe(80)
    expect(engines.every(engine => engine.route.startsWith('/api/v2/adv_notebook/'))).toBe(true)
  })

  it('sends only an explicit key and clears credentials after a denial', async () => {
    const request = vi.fn().mockResolvedValue(Response.json({}, { status: 403 }))
    vi.stubGlobal('fetch', request)
    sessionStorage.setItem('prod-studio-auth-credential', 'old')
    render(<ProdStudioPage />)
    signIn('workspace-key')
    expect(await screen.findByRole('alert')).toHaveTextContent('studio.denied')
    expect(request).toHaveBeenCalledWith('/api/v2/adv_notebook/catalog', expect.objectContaining({
      headers: { 'X-API-Key': 'workspace-key' }, cache: 'no-store',
    }))
    expect(screen.getByLabelText('studio.credential')).toHaveValue('')
    expect(sessionStorage.getItem('prod-studio-auth-credential')).toBeNull()
  })

  it('rejects invalid catalogs and lets a session retry with zero installed modules', async () => {
    const request = vi.fn()
      .mockResolvedValueOnce(Response.json({ routes: [], can_write: 'false' }))
      .mockResolvedValueOnce(Response.json({ routes: [], can_write: false }))
    vi.stubGlobal('fetch', request)
    render(<ProdStudioPage />)
    signIn()
    expect(await screen.findByRole('alert')).toHaveTextContent('studio.error')
    signIn()
    expect(await screen.findByRole('status')).toHaveTextContent('studio.empty')
    expect(request).toHaveBeenCalledTimes(2)
    fireEvent.click(screen.getByText('studio.disconnect'))
    expect(screen.getByLabelText('studio.credential')).toHaveValue('')
  })

  it('recovers the run list and health probe after an outage', async () => {
    const route = engines[0].route
    let available = false
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (url.endsWith('/catalog')) return Response.json({ routes: [route], can_write: false })
      if (!available) return Response.json({ detail: 'Storage unavailable' }, { status: 503 })
      if (url.endsWith('/healthz')) return Response.json({ status: 'healthy' })
      return Response.json({ items: [], total: 0 })
    }))
    render(<ProdStudioPage />)
    signIn()
    expect(await screen.findByText(/HTTP 503: Storage unavailable/)).toBeVisible()
    expect(await screen.findByTestId('health-badge')).toHaveTextContent('degraded')
    available = true
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    fireEvent.click(screen.getByRole('button', { name: 'Probe' }))
    expect(await screen.findByText('No runs recorded yet')).toBeVisible()
    expect(screen.queryByText(/HTTP 503/)).toBeNull()
    expect(screen.getByTestId('health-badge')).toHaveTextContent('healthy')
    expect(screen.getByRole('button', { name: 'Create Run' })).toBeDisabled()
  })

  it('aborts manual requests when a workspace disconnects', async () => {
    const route = engines[0].route
    const pending: AbortSignal[] = []
    let refreshing = false
    vi.stubGlobal('fetch', vi.fn(async (url: string, init: RequestInit) => {
      if (url.endsWith('/catalog')) return Response.json({ routes: [route], can_write: false })
      if (refreshing) {
        const signal = init.signal
        if (!signal) throw new Error('Missing workspace signal')
        pending.push(signal)
        return new Promise<Response>((_, reject) => {
          signal.addEventListener('abort', () => reject(signal.reason), { once: true })
        })
      }
      return Response.json({ items: [], total: 0 })
    }))
    render(<ProdStudioPage />)
    signIn()
    await screen.findByText('No runs recorded yet')
    await screen.findByTestId('health-badge')
    refreshing = true
    fireEvent.click(screen.getByRole('button', { name: 'Refresh' }))
    fireEvent.click(screen.getByRole('button', { name: 'Probe' }))
    expect(pending).toHaveLength(2)
    expect(pending.every(signal => !signal.aborted)).toBe(true)
    fireEvent.click(screen.getByText('studio.disconnect'))
    expect(pending.every(signal => signal.aborted)).toBe(true)
  })

  it.each([true, false])('only loads mounted routes with can_write=%s', async canWrite => {
    const route = engines[0].route
    const request = vi.fn(async (url: string) => {
      if (url.endsWith('/catalog')) return Response.json({ routes: [route], can_write: canWrite })
      if (url.endsWith('/healthz')) return Response.json({ degraded: false })
      return Response.json({ items: [], total: 0 })
    })
    vi.stubGlobal('fetch', request)
    render(<ProdStudioPage />)
    signIn('Bearer signed')
    expect(within(await screen.findByLabelText('studio.feature')).getAllByRole('option')).toHaveLength(1)
    await waitFor(() => expect(request).toHaveBeenCalledWith(route, expect.objectContaining({
      headers: expect.objectContaining({ Authorization: 'Bearer signed' }),
    })))
    const submit = screen.getByRole('button', { name: 'Create Run' })
    if (canWrite) expect(submit).toBeEnabled()
    else expect(submit).toBeDisabled()
    fireEvent.click(screen.getByText('studio.disconnect'))
    expect(screen.queryByRole('option')).toBeNull()
  })
})
