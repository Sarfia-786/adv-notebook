'use client'

import { useEffect, useState } from 'react'
import { Eye, EyeOff, KeyRound, ShieldCheck } from 'lucide-react'
import { AppShell } from '@/components/layout/AppShell'
import { Button } from '@/components/ui/button'
import {
  Card,
  CardContent,
  CardDescription,
  CardHeader,
  CardTitle,
} from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs'
import { Batch1StudioPanel } from '@/components/prod-studio/Batch1StudioPanel'
import { Batch2StudioPanel } from '@/components/prod-studio/Batch2StudioPanel'
import { Batch3StudioPanel } from '@/components/prod-studio/Batch3StudioPanel'
import { Batch4StudioPanel } from '@/components/prod-studio/Batch4StudioPanel'
import { Batch5StudioPanel } from '@/components/prod-studio/Batch5StudioPanel'
import { Batch6StudioPanel } from '@/components/prod-studio/Batch6StudioPanel'
import { Batch7StudioPanel } from '@/components/prod-studio/Batch7StudioPanel'
import { Batch8StudioPanel } from '@/components/prod-studio/Batch8StudioPanel'
import { Batch9StudioPanel } from '@/components/prod-studio/Batch9StudioPanel'
import { Batch10StudioPanel } from '@/components/prod-studio/Batch10StudioPanel'
import { Batch11StudioPanel } from '@/components/prod-studio/Batch11StudioPanel'
import { Batch12StudioPanel } from '@/components/prod-studio/Batch12StudioPanel'
import { Batch13StudioPanel } from '@/components/prod-studio/Batch13StudioPanel'
import { Batch14StudioPanel } from '@/components/prod-studio/Batch14StudioPanel'
import { Batch15StudioPanel } from '@/components/prod-studio/Batch15StudioPanel'
import { Batch16StudioPanel } from '@/components/prod-studio/Batch16StudioPanel'

const SESSION_CREDENTIAL_KEY = 'prod-studio-auth-credential'

const BATCH_TABS = [
  { id: 'batch-1', label: 'Batch 1 (F01–F05)' },
  { id: 'batch-2', label: 'Batch 2 (F06–F10)' },
  { id: 'batch-3', label: 'Batch 3 (F11–F15)' },
  { id: 'batch-4', label: 'Batch 4 (F16–F20)' },
  { id: 'batch-5', label: 'Batch 5 (F21–F25)' },
  { id: 'batch-6', label: 'Batch 6 (F26–F30)' },
  { id: 'batch-7', label: 'Batch 7 (F31–F35)' },
  { id: 'batch-8', label: 'Batch 8 (F36–F40)' },
  { id: 'batch-9', label: 'Batch 9 (F41–F45)' },
  { id: 'batch-10', label: 'Batch 10 (F46–F50)' },
  { id: 'batch-11', label: 'Batch 11 (F51–F55)' },
  { id: 'batch-12', label: 'Batch 12 (F56–F60)' },
  { id: 'batch-13', label: 'Batch 13 (F61–F65)' },
  { id: 'batch-14', label: 'Batch 14 (F66–F70)' },
  { id: 'batch-15', label: 'Batch 15 (F71–F75)' },
  { id: 'batch-16', label: 'Batch 16 (F76–F80)' },
] as const

type BatchTabId = (typeof BATCH_TABS)[number]['id']

export default function ProdStudioPage() {
  const [activeBatch, setActiveBatch] = useState<BatchTabId>('batch-1')
  const [sharedAuthCredential, setSharedAuthCredential] = useState<string>('')
  const [showCredential, setShowCredential] = useState<boolean>(false)
  const [persistInSession, setPersistInSession] = useState<boolean>(false)

  useEffect(() => {
    try {
      const saved = window.sessionStorage.getItem(SESSION_CREDENTIAL_KEY)
      if (saved) {
        setSharedAuthCredential(saved)
        setPersistInSession(true)
      }
    } catch {
      // sessionStorage may be unavailable in restricted contexts
    }
  }, [])

  const handleCredentialChange = (value: string) => {
    setSharedAuthCredential(value)
    if (persistInSession) {
      try {
        if (value.trim().length > 0) {
          window.sessionStorage.setItem(SESSION_CREDENTIAL_KEY, value)
        } else {
          window.sessionStorage.removeItem(SESSION_CREDENTIAL_KEY)
        }
      } catch {
        // Ignore sessionStorage errors
      }
    }
  }

  const handlePersistToggle = (checked: boolean) => {
    setPersistInSession(checked)
    try {
      if (checked && sharedAuthCredential.trim().length > 0) {
        window.sessionStorage.setItem(
          SESSION_CREDENTIAL_KEY,
          sharedAuthCredential
        )
      } else {
        window.sessionStorage.removeItem(SESSION_CREDENTIAL_KEY)
      }
    } catch {
      // Ignore sessionStorage errors
    }
  }

  return (
    <AppShell>
      <div className="flex-1 overflow-y-auto">
        <div className="p-6">
          <div className="mx-auto max-w-7xl space-y-6">
            <div>
              <h1 className="font-display text-2xl font-bold tracking-tight">
                Production Studio · R41-F01 through R41-F80 (All 16 Batches · 80/80)
              </h1>
              <p className="mt-2 text-muted-foreground">
                Manage runs, health probes, optimistic-locking updates, soft deletes, and live
                CloudEvents 1.0 SSE streams across all 55 Production Studio engines. Only the
                selected batch tab is mounted at a time to avoid unnecessary concurrent requests.
              </p>
            </div>

            {/* Shared Session Credential Bar */}
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="flex items-center gap-2 text-base">
                  <ShieldCheck className="h-4 w-4 text-primary" />
                  Shared Session Credentials
                </CardTitle>
                <CardDescription>
                  Requests automatically include your browser session cookie. Optionally supply a{' '}
                  <code className="font-mono text-xs">Bearer &lt;token&gt;</code> (sent as{' '}
                  <code className="font-mono text-xs">Authorization</code>) or a raw API key (sent
                  as <code className="font-mono text-xs">X-API-Key</code>) once for all batch tabs.
                </CardDescription>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="space-y-1.5">
                  <Label
                    htmlFor="prod-studio-shared-credential"
                    className="flex items-center gap-1.5"
                  >
                    <KeyRound className="h-3.5 w-3.5 text-muted-foreground" />
                    API Key or Bearer Token (Optional)
                  </Label>
                  <div className="flex items-center gap-2">
                    <Input
                      id="prod-studio-shared-credential"
                      type={showCredential ? 'text' : 'password'}
                      value={sharedAuthCredential}
                      onChange={(e) => handleCredentialChange(e.target.value)}
                      placeholder="Leave blank for session cookie, or paste Bearer <token> / API key"
                      autoComplete="off"
                      spellCheck={false}
                      className="font-mono text-xs"
                    />
                    <Button
                      type="button"
                      variant="outline"
                      size="icon"
                      onClick={() => setShowCredential((prev) => !prev)}
                      aria-label={
                        showCredential ? 'Hide credential' : 'Show credential'
                      }
                    >
                      {showCredential ? (
                        <EyeOff className="h-4 w-4" />
                      ) : (
                        <Eye className="h-4 w-4" />
                      )}
                    </Button>
                  </div>
                </div>
                <label className="flex cursor-pointer items-center gap-2 text-xs text-muted-foreground">
                  <input
                    type="checkbox"
                    checked={persistInSession}
                    onChange={(e) => handlePersistToggle(e.target.checked)}
                    className="h-3.5 w-3.5 rounded border-input"
                  />
                  Remember credential in sessionStorage for this browser tab (cleared on tab close)
                </label>
              </CardContent>
            </Card>

            {/* Lazy-Mounted Batch 1–10 Tabs */}
            <Tabs
              value={activeBatch}
              onValueChange={(value) => setActiveBatch(value as BatchTabId)}
              className="w-full"
            >
              <div className="overflow-x-auto pb-1">
                <TabsList className="w-full justify-start">
                  {BATCH_TABS.map((tab) => (
                    <TabsTrigger
                      key={tab.id}
                      value={tab.id}
                      className="flex-none px-3 text-xs"
                    >
                      {tab.label}
                    </TabsTrigger>
                  ))}
                </TabsList>
              </div>

              <TabsContent value="batch-1" className="mt-4">
                {activeBatch === 'batch-1' && (
                  <Batch1StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-2" className="mt-4">
                {activeBatch === 'batch-2' && (
                  <Batch2StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-3" className="mt-4">
                {activeBatch === 'batch-3' && (
                  <Batch3StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-4" className="mt-4">
                {activeBatch === 'batch-4' && (
                  <Batch4StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-5" className="mt-4">
                {activeBatch === 'batch-5' && (
                  <Batch5StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-6" className="mt-4">
                {activeBatch === 'batch-6' && (
                  <Batch6StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-7" className="mt-4">
                {activeBatch === 'batch-7' && (
                  <Batch7StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-8" className="mt-4">
                {activeBatch === 'batch-8' && (
                  <Batch8StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-9" className="mt-4">
                {activeBatch === 'batch-9' && (
                  <Batch9StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-10" className="mt-4">
                {activeBatch === 'batch-10' && (
                  <Batch10StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-11" className="mt-4">
                {activeBatch === 'batch-11' && (
                  <Batch11StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-12" className="mt-4">
                {activeBatch === 'batch-12' && (
                  <Batch12StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-13" className="mt-4">
                {activeBatch === 'batch-13' && (
                  <Batch13StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-14" className="mt-4">
                {activeBatch === 'batch-14' && (
                  <Batch14StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-15" className="mt-4">
                {activeBatch === 'batch-15' && (
                  <Batch15StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
              <TabsContent value="batch-16" className="mt-4">
                {activeBatch === 'batch-16' && (
                  <Batch16StudioPanel
                    sharedAuthCredential={sharedAuthCredential}
                    onAuthCredentialChange={handleCredentialChange}
                  />
                )}
              </TabsContent>
            </Tabs>
          </div>
        </div>
      </div>
    </AppShell>
  )
}
