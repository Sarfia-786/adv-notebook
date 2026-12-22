'use client'

import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  Activity,
  AlertCircle,
  CheckCircle2,
  Eye,
  EyeOff,
  KeyRound,
  Pencil,
  Radio,
  RefreshCw,
  Search,
  Send,
  ShieldCheck,
  Square,
  Trash2,
  Wand2,
} from 'lucide-react'
import { Alert, AlertDescription, AlertTitle } from '@/components/ui/alert'
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from '@/components/ui/alert-dialog'
import { Badge } from '@/components/ui/badge'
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
import { Textarea } from '@/components/ui/textarea'
import { LoadingSpinner } from '@/components/common/LoadingSpinner'
import {
  buildAuthHeaders,
  type CloudEventFrame,
  type EngineConfig,
  type EngineRun,
  extractErrorMessage,
  extractRunsFromResponse,
  formatStatusVariant,
  generateIdempotencyKey,
  getRunSummaryText,
  type HealthProbeState,
  isRecord,
  normalizeRun,
  parseSseBlock,
  SSE_RING_BUFFER_CAPACITY,
} from '@/components/prod-studio/prodStudioShared'

export interface ProdStudioEnginePanelProps {
  canWrite?: boolean
  batchNumber: number
  title: string
  subtitle: string
  engines: readonly EngineConfig[]
  sharedAuthCredential?: string
  onAuthCredentialChange?: (val: string) => void
}

const STATUS_FILTER_OPTIONS = [
  'all',
  'completed',
  'active',
  'degraded',
  'flagged',
  'verified',
  'pending',
  'failed',
] as const

export function ProdStudioEnginePanel({
  canWrite = false,
  batchNumber,
  title,
  subtitle,
  engines,
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioEnginePanelProps) {
  const [activeEngineId, setActiveEngineId] = useState<string>(
    engines[0]?.id ?? ''
  )

  // Credential state: controlled by parent when sharedAuthCredential is provided,
  // otherwise held strictly in React state (never persisted to localStorage).
  const [localAuthCredential, setLocalAuthCredential] = useState<string>('')
  const [showApiKey, setShowApiKey] = useState<boolean>(false)
  const isExternallyControlled = sharedAuthCredential !== undefined
  const authCredential = isExternallyControlled
    ? sharedAuthCredential
    : localAuthCredential

  const handleAuthCredentialChange = (value: string) => {
    if (onAuthCredentialChange) {
      onAuthCredentialChange(value)
    }
    if (!isExternallyControlled) {
      setLocalAuthCredential(value)
    }
  }

  const [idempotencyKey, setIdempotencyKey] = useState<string>(() =>
    generateIdempotencyKey(engines[0]?.id ?? `batch-${batchNumber}`)
  )

  // Health probe state
  const [health, setHealth] = useState<HealthProbeState>({
    status: 'loading',
    httpStatus: null,
    detail: 'Probing engine health...',
    checkedAt: null,
  })

  // Create form state (JSON payload per engine)
  const [payloadTextByEngine, setPayloadTextByEngine] = useState<
    Record<string, string>
  >(() => {
    const initial: Record<string, string> = {}
    for (const engine of engines) {
      initial[engine.id] = JSON.stringify(engine.defaultPayload, null, 2)
    }
    return initial
  })
  const [isCreating, setIsCreating] = useState<boolean>(false)
  const [createError, setCreateError] = useState<string | null>(null)
  const [createSuccess, setCreateSuccess] = useState<string | null>(null)

  // Runs list & filtering state
  const [runs, setRuns] = useState<EngineRun[]>([])
  const [isLoadingRuns, setIsLoadingRuns] = useState<boolean>(true)
  const [runsError, setRunsError] = useState<string | null>(null)
  const [searchQuery, setSearchQuery] = useState<string>('')
  const [statusFilter, setStatusFilter] = useState<string>('all')

  // Row mutation states (optimistic-locking PATCH & soft-DELETE with confirmation)
  const [editingRun, setEditingRun] = useState<EngineRun | null>(null)
  const [editPatchText, setEditPatchText] = useState<string>('')
  const [pendingDeleteRun, setPendingDeleteRun] = useState<EngineRun | null>(
    null
  )
  const [mutatingRunId, setMutatingRunId] = useState<string | null>(null)
  const [mutationFeedback, setMutationFeedback] = useState<{
    type: 'success' | 'error'
    message: string
  } | null>(null)

  // Live SSE Stream inspector state (bounded ring buffer)
  const [streamRunId, setStreamRunId] = useState<string | null>(null)
  const [streamStatus, setStreamStatus] = useState<
    'idle' | 'connecting' | 'open' | 'closed' | 'error'
  >('idle')
  const [streamError, setStreamError] = useState<string | null>(null)
  const [streamFrames, setStreamFrames] = useState<CloudEventFrame[]>([])
  const [droppedFrameCount, setDroppedFrameCount] = useState<number>(0)
  const [streamEventFilter, setStreamEventFilter] = useState<string>('')
  const streamAbortRef = useRef<AbortController | null>(null)

  const activeEngine = useMemo(
    () =>
      engines.find((engine) => engine.id === activeEngineId) ?? engines[0],
    [activeEngineId, engines]
  )

  const getHeaders = useCallback(
    (extra?: Record<string, string>): HeadersInit =>
      buildAuthHeaders(authCredential, extra),
    [authCredential]
  )

  const appendStreamFrame = useCallback((frame: CloudEventFrame) => {
    setStreamFrames((prev) => {
      if (prev.length >= SSE_RING_BUFFER_CAPACITY) {
        const overflow = prev.length + 1 - SSE_RING_BUFFER_CAPACITY
        setDroppedFrameCount((count) => count + overflow)
        return [...prev.slice(overflow), frame]
      }
      return [...prev, frame]
    })
  }, [])

  const stopStream = useCallback(() => {
    if (streamAbortRef.current) {
      streamAbortRef.current.abort()
      streamAbortRef.current = null
    }
    setStreamStatus((prev) => (prev === 'idle' ? 'idle' : 'closed'))
  }, [])

  const probeHealth = useCallback(
    async (engine: EngineConfig, signal?: AbortSignal): Promise<HealthProbeState> => {
      try {
        const response = await fetch(`${engine.route}/healthz`, {
          method: 'GET',
          signal,
          credentials: 'include',
          headers: getHeaders({ Accept: 'application/json' }),
          cache: 'no-store',
        })

        let reportedStatus = ''
        let detail = `HTTP ${response.status}`
        try {
          const data: unknown = await response.json()
          if (isRecord(data)) {
            reportedStatus =
              typeof data.status === 'string' ? data.status.toLowerCase() : ''
            if (typeof data.detail === 'string') {
              detail = data.detail
            } else if (typeof data.service === 'string') {
              detail = `${data.service} (${reportedStatus || response.status})`
            } else if (reportedStatus) {
              detail = reportedStatus
            }
          }
        } catch {
          // Non-JSON healthz body
        }

        const isHealthy =
          response.ok &&
          (reportedStatus === '' ||
            reportedStatus === 'healthy' ||
            reportedStatus === 'ok')

        return {
          status: isHealthy ? 'healthy' : 'degraded',
          httpStatus: response.status,
          detail,
          checkedAt: new Date().toLocaleTimeString(),
        }
      } catch (err) {
        const message =
          err instanceof Error ? err.message : 'Network error probing healthz'
        return {
          status: 'degraded',
          httpStatus: null,
          detail: message,
          checkedAt: new Date().toLocaleTimeString(),
        }
      }
    },
    [getHeaders]
  )

  const fetchRuns = useCallback(
    async (engine: EngineConfig, signal?: AbortSignal) => {
      const response = await fetch(engine.route, {
        method: 'GET',
        signal,
        credentials: 'include',
        headers: getHeaders({ Accept: 'application/json' }),
        cache: 'no-store',
      })
      if (!response.ok) throw new Error(await extractErrorMessage(response))
      return extractRunsFromResponse(await response.json())
    },
    [getHeaders]
  )

  const workspaceSignal = useRef<AbortSignal | undefined>(undefined)

  const loadRuns = useCallback(
    (engine: EngineConfig, signal?: AbortSignal) =>
      fetchRuns(engine, signal)
        .then(data => {
          if (!signal?.aborted) setRuns(data)
        })
        .catch((err: unknown) => {
          if (signal?.aborted) return
          setRunsError(
            err instanceof Error ? err.message : 'Failed to load engine runs.'
          )
        })
        .finally(() => {
          if (!signal?.aborted) setIsLoadingRuns(false)
        }),
    [fetchRuns]
  )

  const loadHealth = useCallback(
    (engine: EngineConfig, signal?: AbortSignal) =>
      probeHealth(engine, signal).then(result => {
        if (!signal?.aborted) setHealth(result)
      }),
    [probeHealth]
  )

  function refreshRuns(engine: EngineConfig) {
    setIsLoadingRuns(true)
    setRunsError(null)
    return loadRuns(engine, workspaceSignal.current)
  }

  function refreshHealth(engine: EngineConfig) {
    setHealth({
      status: 'loading',
      httpStatus: null,
      detail: 'Checking healthz...',
      checkedAt: null,
    })
    return loadHealth(engine, workspaceSignal.current)
  }

  function selectEngine(id: string) {
    setIsLoadingRuns(true)
    setActiveEngineId(id)
    setRuns([])
    setRunsError(null)
    setIdempotencyKey(generateIdempotencyKey(id))
    stopStream()
    setStreamRunId(null)
    setStreamFrames([])
    setDroppedFrameCount(0)
    setStreamError(null)
    setEditingRun(null)
    setPendingDeleteRun(null)
    setCreateError(null)
    setCreateSuccess(null)
    setMutationFeedback(null)
    setSearchQuery('')
    setStatusFilter('all')
  }

  useEffect(() => {
    if (!activeEngine) return
    const controller = new AbortController()
    workspaceSignal.current = controller.signal
    void loadHealth(activeEngine, controller.signal)
    void loadRuns(activeEngine, controller.signal)
    return () => controller.abort()
  }, [activeEngine, loadRuns, loadHealth])

  useEffect(() => {
    return () => {
      if (streamAbortRef.current) {
        streamAbortRef.current.abort()
      }
    }
  }, [])

  const filteredRuns = useMemo(() => {
    const query = searchQuery.trim().toLowerCase()
    return runs.filter((run) => {
      if (
        statusFilter !== 'all' &&
        run.status.toLowerCase() !== statusFilter
      ) {
        return false
      }
      if (query.length > 0) {
        return getRunSummaryText(run).toLowerCase().includes(query)
      }
      return true
    })
  }, [runs, searchQuery, statusFilter])

  const filteredFrames = useMemo(() => {
    const filter = streamEventFilter.trim().toLowerCase()
    if (!filter) return streamFrames
    return streamFrames.filter((frame) => {
      const eventType = (frame.type ?? frame.sseEvent).toLowerCase()
      return eventType.includes(filter)
    })
  }, [streamFrames, streamEventFilter])

  const handleCreateRun = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!canWrite) return
    if (!activeEngine) return
    setCreateError(null)
    setCreateSuccess(null)

    const rawPayload = payloadTextByEngine[activeEngine.id] ?? '{}'
    let parsedPayload: unknown
    try {
      parsedPayload = JSON.parse(rawPayload)
    } catch (err) {
      setCreateError(
        `Invalid JSON payload: ${err instanceof Error ? err.message : 'Syntax error'}`
      )
      return
    }

    if (!isRecord(parsedPayload)) {
      setCreateError('Payload must be a JSON object.')
      return
    }

    setIsCreating(true)
    try {
      const extraHeaders: Record<string, string> = {
        'Content-Type': 'application/json',
        Accept: 'application/json',
      }
      const trimmedIdempotency = idempotencyKey.trim()
      if (trimmedIdempotency.length > 0) {
        extraHeaders['Idempotency-Key'] = trimmedIdempotency
      }

      const response = await fetch(activeEngine.route, {
        method: 'POST',
        credentials: 'include',
        headers: getHeaders(extraHeaders),
        body: JSON.stringify(parsedPayload),
      })

      if (!response.ok) {
        throw new Error(await extractErrorMessage(response))
      }

      const created: unknown = await response.json()
      const normalized = normalizeRun(created)
      setCreateSuccess(
        normalized
          ? `Created run ${normalized.id} (status: ${normalized.status}, v${normalized.version}).`
          : 'Run created successfully.'
      )
      setIdempotencyKey(generateIdempotencyKey(activeEngine.id))
      await refreshRuns(activeEngine)
    } catch (err) {
      setCreateError(
        err instanceof Error ? err.message : 'Failed to create run.'
      )
    } finally {
      setIsCreating(false)
    }
  }

  const openEditForRun = (run: EngineRun) => {
    if (!activeEngine) return
    setEditingRun(run)
    setMutationFeedback(null)
    setEditPatchText(
      JSON.stringify(
        {
          ...activeEngine.defaultUpdatePatch,
          expected_version: run.version,
        },
        null,
        2
      )
    )
  }

  const handleUpdateRun = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!canWrite) return
    if (!editingRun || !activeEngine) return
    setMutationFeedback(null)

    let parsedPatch: unknown
    try {
      parsedPatch = JSON.parse(editPatchText)
    } catch (err) {
      setMutationFeedback({
        type: 'error',
        message: `Invalid update JSON: ${err instanceof Error ? err.message : 'Syntax error'}`,
      })
      return
    }

    if (!isRecord(parsedPatch)) {
      setMutationFeedback({
        type: 'error',
        message: 'Update payload must be a JSON object.',
      })
      return
    }

    // Always enforce expected_version for optimistic concurrency control
    const payloadWithVersion: Record<string, unknown> = {
      ...parsedPatch,
      expected_version:
        typeof parsedPatch.expected_version === 'number'
          ? parsedPatch.expected_version
          : editingRun.version,
    }

    setMutatingRunId(editingRun.id)
    try {
      const response = await fetch(
        `${activeEngine.route}/${encodeURIComponent(editingRun.id)}`,
        {
          method: 'PATCH',
          credentials: 'include',
          headers: getHeaders({
            'Content-Type': 'application/json',
            Accept: 'application/json',
          }),
          body: JSON.stringify(payloadWithVersion),
        }
      )

      if (!response.ok) {
        throw new Error(await extractErrorMessage(response))
      }

      const updated: unknown = await response.json()
      const normalized = normalizeRun(updated)
      setMutationFeedback({
        type: 'success',
        message: normalized
          ? `Updated run ${normalized.id} to v${normalized.version} (${normalized.status}).`
          : `Updated run ${editingRun.id}.`,
      })
      setEditingRun(null)
      await refreshRuns(activeEngine)
    } catch (err) {
      setMutationFeedback({
        type: 'error',
        message: err instanceof Error ? err.message : 'Failed to update run.',
      })
    } finally {
      setMutatingRunId(null)
    }
  }

  const handleSoftDeleteRun = async (run: EngineRun) => {
    if (!activeEngine) return
    setMutationFeedback(null)
    setMutatingRunId(run.id)

    try {
      const response = await fetch(
        `${activeEngine.route}/${encodeURIComponent(run.id)}`,
        {
          method: 'DELETE',
          credentials: 'include',
          headers: getHeaders({ Accept: 'application/json' }),
        }
      )

      if (!response.ok) {
        throw new Error(await extractErrorMessage(response))
      }

      setMutationFeedback({
        type: 'success',
        message: `Soft-deleted run ${run.id}.`,
      })
      if (editingRun?.id === run.id) {
        setEditingRun(null)
      }
      if (streamRunId === run.id) {
        stopStream()
      }
      await refreshRuns(activeEngine)
    } catch (err) {
      setMutationFeedback({
        type: 'error',
        message:
          err instanceof Error ? err.message : 'Failed to soft-delete run.',
      })
    } finally {
      setMutatingRunId(null)
      setPendingDeleteRun(null)
    }
  }

  const handleStartStream = async (runId: string) => {
    if (!activeEngine) return
    stopStream()

    const controller = new AbortController()
    streamAbortRef.current = controller
    setStreamRunId(runId)
    setStreamFrames([])
    setDroppedFrameCount(0)
    setStreamError(null)
    setStreamStatus('connecting')

    try {
      const response = await fetch(
        `${activeEngine.route}/${encodeURIComponent(runId)}/stream`,
        {
          method: 'GET',
          credentials: 'include',
          headers: getHeaders({
            Accept: 'text/event-stream',
            'Cache-Control': 'no-cache',
          }),
          signal: controller.signal,
        }
      )

      if (!response.ok) {
        throw new Error(await extractErrorMessage(response))
      }

      if (!response.body) {
        throw new Error(
          'Streaming response body is unavailable in this browser.'
        )
      }

      setStreamStatus('open')
      const reader = response.body.getReader()
      const decoder = new TextDecoder('utf-8')
      let buffer = ''

      while (true) {
        const { done, value } = await reader.read()
        if (done) break
        buffer += decoder.decode(value, { stream: true })

        const parts = buffer.split(/\r?\n\r?\n/)
        buffer = parts.pop() ?? ''

        for (const part of parts) {
          const frame = parseSseBlock(part)
          if (frame) {
            appendStreamFrame(frame)
          }
        }
      }

      const trailing = decoder.decode()
      if (trailing) buffer += trailing
      if (buffer.trim()) {
        const finalFrame = parseSseBlock(buffer)
        if (finalFrame) {
          appendStreamFrame(finalFrame)
        }
      }

      setStreamStatus('closed')
    } catch (err) {
      if (err instanceof DOMException && err.name === 'AbortError') {
        setStreamStatus('closed')
        return
      }
      setStreamStatus('error')
      setStreamError(
        err instanceof Error
          ? err.message
          : 'SSE stream disconnected with error.'
      )
    } finally {
      if (streamAbortRef.current === controller) {
        streamAbortRef.current = null
      }
    }
  }

  const handleResetDefaultPayload = () => {
    if (!activeEngine) return
    setPayloadTextByEngine((prev) => ({
      ...prev,
      [activeEngine.id]: JSON.stringify(activeEngine.defaultPayload, null, 2),
    }))
    setCreateError(null)
  }

  if (!activeEngine) {
    return null
  }

  return (
    <div className="space-y-6">
      {/* Batch Header & Request Credentials */}
      <Card>
        <CardHeader className="pb-4">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div>
              <CardTitle className="flex items-center gap-2 text-base">
                <ShieldCheck className="h-4 w-4 text-primary" />
                {title}
              </CardTitle>
              <CardDescription className="mt-1">{subtitle}</CardDescription>
            </div>
            <div className="flex items-center gap-2">
              <span data-testid={`health-badge-batch-${batchNumber}`}>
                {health.status === 'loading' ? (
                  <Badge variant="outline" className="gap-1.5">
                    <LoadingSpinner size="sm" className="h-3 w-3" />
                    Probing healthz
                  </Badge>
                ) : health.status === 'healthy' ? (
                  <Badge
                    variant="default"
                    className="gap-1.5"
                    title={health.detail}
                    data-testid="health-badge"
                  >
                    <CheckCircle2 className="h-3.5 w-3.5" />
                    healthy
                  </Badge>
                ) : (
                  <Badge
                    variant="destructive"
                    className="gap-1.5"
                    title={health.detail}
                    data-testid="health-badge"
                  >
                    <AlertCircle className="h-3.5 w-3.5" />
                    degraded
                  </Badge>
                )}
              </span>
              <Button
                type="button"
                variant="outline"
                size="sm"
                onClick={() => void refreshHealth(activeEngine)}
                disabled={health.status === 'loading'}
              >
                <Activity className="h-3.5 w-3.5" />
                Probe
              </Button>
            </div>
          </div>
        </CardHeader>
        <CardContent>
          <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
            {!isExternallyControlled && (
              <div className="space-y-1.5">
                <Label
                  htmlFor={`batch${batchNumber}-api-key`}
                  className="flex items-center gap-1.5"
                >
                  <KeyRound className="h-3.5 w-3.5 text-muted-foreground" />
                  X-API-Key or Bearer Token (Optional)
                </Label>
                <div className="flex items-center gap-2">
                  <Input
                    id={`batch${batchNumber}-api-key`}
                    type={showApiKey ? 'text' : 'password'}
                    value={authCredential}
                    onChange={(e) => handleAuthCredentialChange(e.target.value)}
                    placeholder="Bearer <token> or raw API key"
                    autoComplete="off"
                    spellCheck={false}
                    className="font-mono text-xs"
                  />
                  <Button
                    type="button"
                    variant="outline"
                    size="icon"
                    onClick={() => setShowApiKey((prev) => !prev)}
                    aria-label={
                      showApiKey ? 'Hide credential' : 'Show credential'
                    }
                  >
                    {showApiKey ? (
                      <EyeOff className="h-4 w-4" />
                    ) : (
                      <Eye className="h-4 w-4" />
                    )}
                  </Button>
                </div>
              </div>
            )}

            <div
              className={`space-y-1.5 ${isExternallyControlled ? 'md:col-span-2' : ''}`}
            >
              <Label htmlFor={`batch${batchNumber}-idempotency-key`}>
                Idempotency-Key
              </Label>
              <div className="flex items-center gap-2">
                <Input
                  id={`batch${batchNumber}-idempotency-key`}
                  type="text"
                  value={idempotencyKey}
                  onChange={(e) => setIdempotencyKey(e.target.value)}
                  placeholder="Auto-generated per create request"
                  spellCheck={false}
                  className="font-mono text-xs"
                />
                <Button
                  type="button"
                  variant="outline"
                  size="sm"
                  onClick={() =>
                    setIdempotencyKey(generateIdempotencyKey(activeEngine.id))
                  }
                >
                  <Wand2 className="h-3.5 w-3.5" />
                  Generate
                </Button>
              </div>
            </div>
          </div>
          {health.checkedAt && (
            <p className="mt-3 text-xs text-muted-foreground">
              Healthz ({activeEngine.route}/healthz):{' '}
              <span className="font-mono">{health.detail}</span> · Last checked
              at {health.checkedAt}
            </p>
          )}
        </CardContent>
      </Card>

      {/* Engine Selector Tabs */}
      <Tabs
        value={activeEngineId}
        onValueChange={selectEngine}
        className="w-full"
      >
        <div className="overflow-x-auto">
          <TabsList className="w-full justify-start">
            {engines.map((engine) => (
              <TabsTrigger
                key={engine.id}
                value={engine.id}
                className="flex-none px-3"
              >
                {engine.shortLabel}
              </TabsTrigger>
            ))}
          </TabsList>
        </div>

        {engines.map((engine) => (
          <TabsContent
            key={engine.id}
            value={engine.id}
            className="mt-4 space-y-6"
          >
            {/* Create Run Panel */}
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-start justify-between gap-2">
                  <div>
                    <CardTitle className="text-lg">
                      {engine.id} · {engine.name}
                    </CardTitle>
                    <CardDescription className="mt-1">
                      {engine.description}
                    </CardDescription>
                  </div>
                  <Badge variant="outline" className="font-mono text-[11px]">
                    POST {engine.route}
                  </Badge>
                </div>
              </CardHeader>
              <CardContent>
                <form onSubmit={handleCreateRun} className="space-y-4">
                  <div className="space-y-2">
                    <div className="flex items-center justify-between">
                      <Label htmlFor={`payload-${engine.id}`}>
                        Run JSON Payload
                      </Label>
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={handleResetDefaultPayload}
                      >
                        Reset Default
                      </Button>
                    </div>
                    <Textarea
                      id={`payload-${engine.id}`}
                      rows={8}
                      value={payloadTextByEngine[engine.id] ?? '{}'}
                      onChange={(e) =>
                        setPayloadTextByEngine((prev) => ({
                          ...prev,
                          [engine.id]: e.target.value,
                        }))
                      }
                      spellCheck={false}
                      className="font-mono text-xs leading-relaxed"
                    />
                  </div>

                  {createError && (
                    <Alert variant="destructive">
                      <AlertCircle className="h-4 w-4" />
                      <AlertTitle>Create Failed</AlertTitle>
                      <AlertDescription>{createError}</AlertDescription>
                    </Alert>
                  )}

                  {createSuccess && (
                    <Alert>
                      <CheckCircle2 className="h-4 w-4 text-primary" />
                      <AlertTitle>Run Submitted</AlertTitle>
                      <AlertDescription>{createSuccess}</AlertDescription>
                    </Alert>
                  )}

                  <div className="flex items-center justify-end gap-2">
                    <Button type="submit" disabled={!canWrite || isCreating || !idempotencyKey.trim()}>
                      {isCreating ? (
                        <LoadingSpinner size="sm" />
                      ) : (
                        <Send className="h-4 w-4" />
                      )}
                      {isCreating ? 'Creating Run...' : 'Create Run'}
                    </Button>
                  </div>
                </form>
              </CardContent>
            </Card>

            {/* Runs List & CRUD Table */}
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle className="text-lg">Engine Runs</CardTitle>
                    <CardDescription>
                      Live records from{' '}
                      <code className="font-mono text-xs">
                        GET {engine.route}
                      </code>
                    </CardDescription>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    size="sm"
                    onClick={() => void refreshRuns(engine)}
                    disabled={isLoadingRuns}
                  >
                    <RefreshCw
                      className={`h-3.5 w-3.5 ${isLoadingRuns ? 'animate-spin' : ''}`}
                    />
                    Refresh
                  </Button>
                </div>
              </CardHeader>
              <CardContent className="space-y-4">
                {/* Search & Status Filter Controls */}
                <div className="flex flex-col gap-3 sm:flex-row sm:items-center">
                  <div className="relative flex-1">
                    <Search className="pointer-events-none absolute left-2.5 top-2.5 h-4 w-4 text-muted-foreground" />
                    <Input
                      type="search"
                      value={searchQuery}
                      onChange={(e) => setSearchQuery(e.target.value)}
                      placeholder="Filter runs by ID or summary..."
                      aria-label="Filter runs by ID or summary"
                      className="pl-8 text-sm"
                    />
                  </div>
                  <div className="flex items-center gap-2">
                    <Label
                      htmlFor={`status-filter-${engine.id}`}
                      className="whitespace-nowrap text-xs text-muted-foreground"
                    >
                      Status
                    </Label>
                    <select
                      id={`status-filter-${engine.id}`}
                      value={statusFilter}
                      onChange={(e) => setStatusFilter(e.target.value)}
                      aria-label="Filter runs by status"
                      className="h-9 rounded-md border border-input bg-background px-3 py-1 text-sm shadow-xs focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
                    >
                      {STATUS_FILTER_OPTIONS.map((option) => (
                        <option key={option} value={option}>
                          {option}
                        </option>
                      ))}
                    </select>
                  </div>
                </div>

                {mutationFeedback && (
                  <Alert
                    variant={
                      mutationFeedback.type === 'error'
                        ? 'destructive'
                        : 'default'
                    }
                  >
                    {mutationFeedback.type === 'error' ? (
                      <AlertCircle className="h-4 w-4" />
                    ) : (
                      <CheckCircle2 className="h-4 w-4 text-primary" />
                    )}
                    <AlertTitle>
                      {mutationFeedback.type === 'error'
                        ? 'Operation Error'
                        : 'Operation Succeeded'}
                    </AlertTitle>
                    <AlertDescription>
                      {mutationFeedback.message}
                    </AlertDescription>
                  </Alert>
                )}

                {runsError && (
                  <Alert variant="destructive">
                    <AlertCircle className="h-4 w-4" />
                    <AlertTitle>Failed to Load Runs</AlertTitle>
                    <AlertDescription>{runsError}</AlertDescription>
                  </Alert>
                )}

                {isLoadingRuns ? (
                  <div className="flex items-center justify-center gap-3 py-10 text-sm text-muted-foreground">
                    <LoadingSpinner size="md" />
                    <span>Loading {engine.id} runs...</span>
                  </div>
                ) : runs.length === 0 && !runsError ? (
                  <div className="rounded-md border border-dashed py-10 text-center">
                    <p className="text-sm font-medium">No runs recorded yet</p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      Submit a JSON payload above to create the first{' '}
                      {engine.id} run.
                    </p>
                  </div>
                ) : filteredRuns.length === 0 && runs.length > 0 ? (
                  <div className="rounded-md border border-dashed py-8 text-center">
                    <p className="text-sm font-medium">
                      No matching runs found
                    </p>
                    <p className="mt-1 text-xs text-muted-foreground">
                      Try adjusting your search query or status filter.
                    </p>
                  </div>
                ) : filteredRuns.length > 0 ? (
                  <div className="overflow-x-auto rounded-md border">
                    <table className="w-full text-left text-sm">
                      <caption className="sr-only">
                        Engine runs for {engine.id} ({engine.name})
                      </caption>
                      <thead className="border-b bg-muted/40 text-xs uppercase text-muted-foreground">
                        <tr>
                          <th scope="col" className="px-4 py-2.5 font-medium">
                            ID
                          </th>
                          <th scope="col" className="px-4 py-2.5 font-medium">
                            Status
                          </th>
                          <th scope="col" className="px-4 py-2.5 font-medium">
                            Version
                          </th>
                          <th scope="col" className="px-4 py-2.5 font-medium">
                            Audit Checksum
                          </th>
                          <th scope="col" className="px-4 py-2.5 font-medium">
                            Latency (ms)
                          </th>
                          <th
                            scope="col"
                            className="px-4 py-2.5 text-right font-medium"
                          >
                            Actions
                          </th>
                        </tr>
                      </thead>
                      <tbody className="divide-y">
                        {filteredRuns.map((run) => {
                          const isRowMutating = mutatingRunId === run.id
                          const isStreamingThisRow =
                            streamRunId === run.id &&
                            (streamStatus === 'open' ||
                              streamStatus === 'connecting')
                          return (
                            <tr
                              key={run.id}
                              className="transition-colors hover:bg-muted/20"
                            >
                              <td className="px-4 py-3 font-mono text-xs">
                                {run.id}
                              </td>
                              <td className="px-4 py-3">
                                <Badge variant={formatStatusVariant(run.status)}>
                                  {run.status}
                                </Badge>
                              </td>
                              <td className="px-4 py-3 font-mono text-xs">
                                v{run.version}
                              </td>
                              <td
                                className="px-4 py-3 font-mono text-xs text-muted-foreground"
                                title={run.audit_checksum ?? undefined}
                              >
                                {run.audit_checksum
                                  ? `${run.audit_checksum.slice(0, 12)}…`
                                  : '—'}
                              </td>
                              <td className="px-4 py-3 font-mono text-xs">
                                {run.latency_ms !== null
                                  ? `${run.latency_ms.toFixed(1)} ms`
                                  : '—'}
                              </td>
                              <td className="px-4 py-3">
                                <div className="flex items-center justify-end gap-1.5">
                                  <Button
                                    type="button"
                                    variant={
                                      isStreamingThisRow ? 'default' : 'outline'
                                    }
                                    size="sm"
                                    aria-label={
                                      isStreamingThisRow
                                        ? `Stop SSE stream for run ${run.id}`
                                        : `Stream SSE events for run ${run.id}`
                                    }
                                    onClick={() =>
                                      isStreamingThisRow
                                        ? stopStream()
                                        : void handleStartStream(run.id)
                                    }
                                    disabled={isRowMutating}
                                  >
                                    {isStreamingThisRow ? (
                                      <>
                                        <Square className="h-3.5 w-3.5" />
                                        Stop SSE
                                      </>
                                    ) : (
                                      <>
                                        <Radio className="h-3.5 w-3.5" />
                                        Stream
                                      </>
                                    )}
                                  </Button>
                                  <Button
                                    type="button"
                                    variant="outline"
                                    size="sm"
                                    aria-label={`Update run ${run.id}`}
                                    onClick={() => openEditForRun(run)}
                                    disabled={!canWrite || isRowMutating}
                                  >
                                    <Pencil className="h-3.5 w-3.5" />
                                    Update
                                  </Button>
                                  <Button
                                    type="button"
                                    variant="destructive"
                                    size="sm"
                                    aria-label={`Delete run ${run.id}`}
                                    onClick={() => setPendingDeleteRun(run)}
                                    disabled={!canWrite || isRowMutating}
                                  >
                                    {isRowMutating ? (
                                      <LoadingSpinner size="sm" />
                                    ) : (
                                      <Trash2 className="h-3.5 w-3.5" />
                                    )}
                                    Delete
                                  </Button>
                                </div>
                              </td>
                            </tr>
                          )
                        })}
                      </tbody>
                    </table>
                  </div>
                ) : null}

                {/* Optimistic-Locking PATCH Editor */}
                {editingRun && (
                  <div className="space-y-3 rounded-lg border bg-muted/20 p-4">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <div>
                        <h3 className="text-sm font-semibold">
                          Update Run{' '}
                          <code className="font-mono text-xs">
                            {editingRun.id}
                          </code>
                        </h3>
                        <p className="text-xs text-muted-foreground">
                          Sends{' '}
                          <code className="font-mono">
                            PATCH {engine.route}/{editingRun.id}
                          </code>{' '}
                          with{' '}
                          <code className="font-mono">
                            expected_version: {editingRun.version}
                          </code>{' '}
                          for optimistic concurrency control.
                        </p>
                      </div>
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => setEditingRun(null)}
                      >
                        Cancel
                      </Button>
                    </div>
                    <form onSubmit={handleUpdateRun} className="space-y-3">
                      <div className="space-y-1.5">
                        <Label htmlFor={`patch-editor-${engine.id}`}>
                          PATCH JSON Payload
                        </Label>
                        <Textarea
                          id={`patch-editor-${engine.id}`}
                          aria-label={`PATCH JSON payload for run ${editingRun.id}`}
                          rows={6}
                          value={editPatchText}
                          onChange={(e) => setEditPatchText(e.target.value)}
                          spellCheck={false}
                          className="font-mono text-xs"
                        />
                      </div>
                      <div className="flex justify-end gap-2">
                        <Button
                          type="submit"
                          size="sm"
                          disabled={mutatingRunId === editingRun.id}
                        >
                          {mutatingRunId === editingRun.id ? (
                            <LoadingSpinner size="sm" />
                          ) : (
                            <Pencil className="h-3.5 w-3.5" />
                          )}
                          Apply PATCH (v{editingRun.version})
                        </Button>
                      </div>
                    </form>
                  </div>
                )}
              </CardContent>
            </Card>

            {/* Live SSE CloudEvents 1.0 Stream Inspector (Bounded Ring Buffer) */}
            <Card>
              <CardHeader>
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <CardTitle className="flex items-center gap-2 text-lg">
                      <Radio className="h-4 w-4 text-primary" />
                      Live SSE Stream Inspector (CloudEvents 1.0)
                    </CardTitle>
                    <CardDescription>
                      {streamRunId ? (
                        <>
                          Inspecting{' '}
                          <code className="font-mono text-xs">
                            GET {engine.route}/{streamRunId}/stream
                          </code>{' '}
                          (ring buffer capped at {SSE_RING_BUFFER_CAPACITY}{' '}
                          frames)
                        </>
                      ) : (
                        `Select Stream on any run above to inspect live CloudEvents 1.0 frames (capped at ${SSE_RING_BUFFER_CAPACITY} frames).`
                      )}
                    </CardDescription>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge
                      variant={
                        streamStatus === 'open'
                          ? 'default'
                          : streamStatus === 'error'
                            ? 'destructive'
                            : 'outline'
                      }
                    >
                      {streamStatus}
                    </Badge>
                    <Badge variant="outline" className="font-mono text-[11px]">
                      {streamFrames.length}/{SSE_RING_BUFFER_CAPACITY} frames
                    </Badge>
                    {droppedFrameCount > 0 && (
                      <Badge
                        variant="secondary"
                        className="font-mono text-[11px]"
                        data-testid="sse-dropped-counter"
                      >
                        {droppedFrameCount} dropped
                      </Badge>
                    )}
                    {(streamStatus === 'open' ||
                      streamStatus === 'connecting') && (
                      <Button
                        type="button"
                        variant="outline"
                        size="sm"
                        onClick={stopStream}
                      >
                        <Square className="h-3.5 w-3.5" />
                        Disconnect
                      </Button>
                    )}
                    {(streamFrames.length > 0 || droppedFrameCount > 0) && (
                      <Button
                        type="button"
                        variant="ghost"
                        size="sm"
                        onClick={() => {
                          setStreamFrames([])
                          setDroppedFrameCount(0)
                        }}
                      >
                        Clear
                      </Button>
                    )}
                  </div>
                </div>
              </CardHeader>
              <CardContent className="space-y-3">
                <div className="flex items-center gap-2">
                  <Label
                    htmlFor={`sse-filter-${engine.id}`}
                    className="whitespace-nowrap text-xs text-muted-foreground"
                  >
                    Event Type
                  </Label>
                  <Input
                    id={`sse-filter-${engine.id}`}
                    type="search"
                    value={streamEventFilter}
                    onChange={(e) => setStreamEventFilter(e.target.value)}
                    placeholder="Filter by event type..."
                    aria-label="Filter SSE frames by event type"
                    className="max-w-sm font-mono text-xs"
                  />
                </div>

                {streamError && (
                  <Alert variant="destructive">
                    <AlertCircle className="h-4 w-4" />
                    <AlertTitle>Stream Error</AlertTitle>
                    <AlertDescription>{streamError}</AlertDescription>
                  </Alert>
                )}

                {streamFrames.length === 0 ? (
                  <div className="rounded-md border border-dashed py-8 text-center text-xs text-muted-foreground">
                    {streamStatus === 'connecting' || streamStatus === 'open'
                      ? 'Connected. Waiting for CloudEvents 1.0 frames...'
                      : 'No SSE frames received yet.'}
                  </div>
                ) : filteredFrames.length === 0 ? (
                  <div className="rounded-md border border-dashed py-8 text-center text-xs text-muted-foreground">
                    No SSE frames match event type filter &ldquo;
                    {streamEventFilter}&rdquo;.
                  </div>
                ) : (
                  <div className="max-h-96 space-y-2.5 overflow-y-auto pr-1">
                    {filteredFrames.map((frame, index) => (
                      <div
                        key={`${frame.id ?? frame.sseId ?? index}-${frame.receivedAt}`}
                        className="space-y-2 rounded-md border bg-muted/20 p-3"
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <Badge
                              variant="outline"
                              className="font-mono text-[11px]"
                            >
                              {frame.type ?? frame.sseEvent}
                            </Badge>
                            {frame.specversion && (
                              <Badge
                                variant="secondary"
                                className="font-mono text-[11px]"
                              >
                                ce/{frame.specversion}
                              </Badge>
                            )}
                            {frame.source && (
                              <span className="font-mono text-muted-foreground">
                                {frame.source}
                              </span>
                            )}
                          </div>
                          <span className="font-mono text-[11px] text-muted-foreground">
                            {frame.time ?? frame.receivedAt}
                          </span>
                        </div>
                        <pre className="overflow-x-auto rounded bg-background p-2.5 font-mono text-xs leading-relaxed">
                          {frame.data !== undefined
                            ? JSON.stringify(frame.data, null, 2)
                            : frame.rawText}
                        </pre>
                      </div>
                    ))}
                  </div>
                )}
              </CardContent>
            </Card>
          </TabsContent>
        ))}
      </Tabs>

      {/* Soft-Delete Confirmation Modal */}
      <AlertDialog
        open={pendingDeleteRun !== null}
        onOpenChange={(open) => {
          if (!open) setPendingDeleteRun(null)
        }}
      >
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Confirm Soft Delete</AlertDialogTitle>
            <AlertDialogDescription>
              This will send{' '}
              <code className="font-mono text-xs">
                DELETE {activeEngine.route}/{pendingDeleteRun?.id ?? ''}
              </code>{' '}
              to soft-delete run{' '}
              <span className="font-mono font-medium">
                {pendingDeleteRun?.id ?? ''}
              </span>
              . Active SSE streams for this run will be closed.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              onClick={() => {
                if (pendingDeleteRun) {
                  void handleSoftDeleteRun(pendingDeleteRun)
                }
              }}
              className="bg-destructive text-destructive-foreground hover:bg-destructive/90"
            >
              Confirm Delete
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
