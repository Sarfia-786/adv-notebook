'use client'

import { useEffect, useState, type FormEvent } from 'react'
import { AppShell } from '@/components/layout/AppShell'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { engines } from '@/components/prod-studio/catalog'
import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import { buildAuthHeaders, isRecord, type EngineConfig } from '@/components/prod-studio/prodStudioShared'
import { useTranslation } from '@/lib/hooks/use-translation'

interface Connection {
  credential: string
  available: EngineConfig[]
  canWrite: boolean
}

export default function ProdStudioPage() {
  const { t } = useTranslation()
  const [connection, setConnection] = useState<Connection | null>(null)
  const [selected, setSelected] = useState('')
  const [pending, setPending] = useState(false)
  const [error, setError] = useState<'studio.denied' | 'studio.error' | null>(null)

  useEffect(() => {
    // Clean up the previous Studio's opt-in plaintext session storage.
    try {
      sessionStorage.removeItem('prod-studio-auth-credential')
    } catch (cause) {
      if (!(cause instanceof DOMException && cause.name === 'SecurityError')) throw cause
    }
  }, [])

  async function connect(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const form = event.currentTarget
    const credential = String(new FormData(form).get('credential') ?? '').trim()
    setPending(true)
    setError(null)
    try {
      const response = await fetch('/api/v2/adv_notebook/catalog', {
        headers: buildAuthHeaders(credential),
        credentials: 'same-origin',
        cache: 'no-store',
        signal: AbortSignal.timeout(15000),
      })
      if (!response.ok) {
        setError([401, 403].includes(response.status) ? 'studio.denied' : 'studio.error')
        return
      }
      const data: unknown = await response.json()
      if (!isRecord(data) || !Array.isArray(data.routes) ||
          !data.routes.every(route => typeof route === 'string') ||
          typeof data.can_write !== 'boolean') {
        setError('studio.error')
        return
      }
      const routes = new Set(data.routes)
      const available = engines.filter(engine => routes.has(engine.route))
      if (routes.size > 0 && available.length === 0) {
        setError('studio.error')
        return
      }
      setSelected(available[0]?.id ?? '')
      setConnection({ credential, available, canWrite: data.can_write })
    } catch {
      setError('studio.error')
    } finally {
      form.reset()
      setPending(false)
    }
  }

  const active = connection?.available.find(engine => engine.id === selected)
  return (
    <AppShell>
      <div className="mx-auto w-full max-w-6xl space-y-6 overflow-y-auto p-6">
        <Card>
          <CardHeader>
            <CardTitle><h1>{t('studio.title')}</h1></CardTitle>
          </CardHeader>
          <CardContent>
            {!connection ? (
              <form onSubmit={connect} className="max-w-xl space-y-3">
                <Label htmlFor="studio-credential">{t('studio.credential')}</Label>
                <Input type="password" id="studio-credential" name="credential"
                  autoComplete="off" disabled={pending} aria-describedby="credential-help" />
                <p id="credential-help" className="text-sm text-muted-foreground">{t('studio.hint')}</p>
                {error && <p role="alert" className="text-destructive">{t(error)}</p>}
                <Button type="submit" disabled={pending}>{pending ? t('common.loading') : t('studio.connect')}</Button>
              </form>
            ) : (
              <div className="flex flex-wrap items-center gap-4">
                {active ? (
                  <>
                    <Label htmlFor="studio-feature">{t('studio.feature')}</Label>
                    <select id="studio-feature" className="max-w-full rounded-md border bg-background p-2"
                      value={selected} onChange={event => setSelected(event.target.value)}>
                      {connection.available.map(engine =>
                        <option key={engine.id} value={engine.id}>{engine.shortLabel}</option>
                      )}
                    </select>
                    {!connection.canWrite && <span>{t('studio.readOnly')}</span>}
                  </>
                ) : <p role="status">{t('studio.empty')}</p>}
                <Button variant="outline" onClick={() => setConnection(null)}>{t('studio.disconnect')}</Button>
              </div>
            )}
          </CardContent>
        </Card>
        {connection && active && (
          <ProdStudioEnginePanel key={active.id} engines={[active]} title={active.name}
            subtitle={active.description} batchNumber={Math.ceil(Number(active.id.slice(-2)) / 5)}
            sharedAuthCredential={connection.credential} canWrite={connection.canWrite} />
        )}
      </div>
    </AppShell>
  )
}
