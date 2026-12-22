export interface EngineConfig<TId extends string = string> {
  id: TId
  shortLabel: string
  name: string
  description: string
  route: string
  defaultPayload: Record<string, unknown>
  defaultUpdatePatch: Record<string, unknown>
}

export interface EngineRun {
  id: string
  status: string
  version: number
  audit_checksum: string | null
  latency_ms: number | null
  created_at?: string | null
  updated_at?: string | null
  deleted_at?: string | null
  raw: Record<string, unknown>
}

export interface HealthProbeState {
  status: 'loading' | 'healthy' | 'degraded'
  httpStatus: number | null
  detail: string
  checkedAt: string | null
}

export interface CloudEventFrame {
  receivedAt: string
  sseEvent: string
  sseId: string | null
  specversion?: string
  id?: string
  source?: string
  type?: string
  time?: string
  subject?: string
  datacontenttype?: string
  data?: unknown
  rawText: string
}

export interface ProdStudioBatchPanelProps {
  sharedAuthCredential?: string
  onAuthCredentialChange?: (val: string) => void
}

export const SSE_RING_BUFFER_CAPACITY = 200

export function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null && !Array.isArray(value)
}

export function generateIdempotencyKey(engineId: string): string {
  const randomPart =
    typeof crypto !== 'undefined' && typeof crypto.randomUUID === 'function'
      ? crypto.randomUUID()
      : `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`
  return `${engineId.toLowerCase()}-${randomPart}`
}

/**
 * Builds standard request headers supporting both Bearer tokens (`Authorization`)
 * and raw API keys (`X-API-Key`) alongside browser session cookies.
 */
export function buildAuthHeaders(
  credential: string,
  extra?: Record<string, string>
): HeadersInit {
  const headers: Record<string, string> = {
    ...extra,
  }
  const trimmed = credential.trim()
  if (trimmed.length > 0) {
    if (trimmed.toLowerCase().startsWith('bearer ')) {
      headers['Authorization'] = trimmed
    } else {
      headers['X-API-Key'] = trimmed
    }
  }
  return headers
}

export function normalizeRun(item: unknown): EngineRun | null {
  if (!isRecord(item)) return null
  const rawId = item.id ?? item.run_id
  if (typeof rawId !== 'string' && typeof rawId !== 'number') return null

  const rawVersion = item.version
  const parsedVersion =
    typeof rawVersion === 'number' && Number.isFinite(rawVersion)
      ? rawVersion
      : typeof rawVersion === 'string' && !Number.isNaN(Number(rawVersion))
        ? Number(rawVersion)
        : 1

  const rawLatency = item.latency_ms
  const parsedLatency =
    typeof rawLatency === 'number' && Number.isFinite(rawLatency)
      ? rawLatency
      : typeof rawLatency === 'string' &&
          rawLatency.trim() !== '' &&
          !Number.isNaN(Number(rawLatency))
        ? Number(rawLatency)
        : null

  const checksum =
    typeof item.audit_checksum === 'string' && item.audit_checksum.length > 0
      ? item.audit_checksum
      : null

  return {
    id: String(rawId),
    status: typeof item.status === 'string' ? item.status : 'unknown',
    version: parsedVersion,
    audit_checksum: checksum,
    latency_ms: parsedLatency,
    created_at: typeof item.created_at === 'string' ? item.created_at : null,
    updated_at: typeof item.updated_at === 'string' ? item.updated_at : null,
    deleted_at: typeof item.deleted_at === 'string' ? item.deleted_at : null,
    raw: item,
  }
}

export function extractRunsFromResponse(body: unknown): EngineRun[] {
  if (Array.isArray(body)) {
    return body.map(normalizeRun).filter((r): r is EngineRun => r !== null)
  }
  if (isRecord(body)) {
    const candidates = body.items ?? body.runs ?? body.data ?? body.results
    if (Array.isArray(candidates)) {
      return candidates
        .map(normalizeRun)
        .filter((r): r is EngineRun => r !== null)
    }
  }
  return []
}

export async function extractErrorMessage(response: Response): Promise<string> {
  const statusLabel = `HTTP ${response.status} ${response.statusText}`.trim()
  try {
    const contentType = response.headers.get('content-type') || ''
    if (contentType.includes('application/json')) {
      const json: unknown = await response.json()
      if (isRecord(json)) {
        if (typeof json.detail === 'string') return `${statusLabel}: ${json.detail}`
        if (typeof json.message === 'string') return `${statusLabel}: ${json.message}`
        if (typeof json.error === 'string') return `${statusLabel}: ${json.error}`
        if (Array.isArray(json.detail)) {
          return `${statusLabel}: ${JSON.stringify(json.detail)}`
        }
      }
    }
    const text = await response.text()
    if (text.trim()) {
      return `${statusLabel}: ${text.trim().slice(0, 300)}`
    }
  } catch {
    // Fall through to status label if body cannot be read
  }
  return statusLabel
}

export function parseSseBlock(block: string): CloudEventFrame | null {
  const lines = block.split(/\r?\n/)
  let sseEvent = 'message'
  let sseId: string | null = null
  const dataLines: string[] = []

  for (const line of lines) {
    if (!line || line.startsWith(':')) continue
    const colonIdx = line.indexOf(':')
    const field = colonIdx === -1 ? line : line.slice(0, colonIdx)
    const rawValue = colonIdx === -1 ? '' : line.slice(colonIdx + 1)
    const value = rawValue.startsWith(' ') ? rawValue.slice(1) : rawValue

    if (field === 'event') sseEvent = value
    else if (field === 'id') sseId = value
    else if (field === 'data') dataLines.push(value)
  }

  if (dataLines.length === 0) return null
  const rawText = dataLines.join('\n')
  const receivedAt = new Date().toISOString()

  try {
    const parsed: unknown = JSON.parse(rawText)
    if (isRecord(parsed)) {
      return {
        receivedAt,
        sseEvent,
        sseId,
        specversion:
          typeof parsed.specversion === 'string' ? parsed.specversion : undefined,
        id: typeof parsed.id === 'string' ? parsed.id : undefined,
        source: typeof parsed.source === 'string' ? parsed.source : undefined,
        type: typeof parsed.type === 'string' ? parsed.type : undefined,
        time: typeof parsed.time === 'string' ? parsed.time : undefined,
        subject: typeof parsed.subject === 'string' ? parsed.subject : undefined,
        datacontenttype:
          typeof parsed.datacontenttype === 'string'
            ? parsed.datacontenttype
            : undefined,
        data: 'data' in parsed ? parsed.data : parsed,
        rawText,
      }
    }
  } catch {
    // Keep non-JSON frame as rawText
  }

  return {
    receivedAt,
    sseEvent,
    sseId,
    rawText,
  }
}

export function formatStatusVariant(
  status: string
): 'default' | 'secondary' | 'destructive' | 'outline' {
  const normalized = status.toLowerCase()
  if (
    normalized === 'completed' ||
    normalized === 'succeeded' ||
    normalized === 'healthy' ||
    normalized === 'active' ||
    normalized === 'verified' ||
    normalized === 'optimized' ||
    normalized === 'rendered' ||
    normalized === 'delivered' ||
    normalized === 'synced' ||
    normalized === 'enriched' ||
    normalized === 'extracted' ||
    normalized === 'reconciled' ||
    normalized === 'published' ||
    normalized === 'replicated' ||
    normalized === 'indexed' ||
    normalized === 'ocr_completed' ||
    normalized === 'cached' ||
    normalized === 'synthesized' ||
    normalized === 'grounded' ||
    normalized === 'reviewed' ||
    normalized === 'resumed'
  ) {
    return 'default'
  }
  if (
    normalized === 'failed' ||
    normalized === 'error' ||
    normalized === 'deleted' ||
    normalized === 'degraded' ||
    normalized === 'suspended'
  ) {
    return 'destructive'
  }
  if (
    normalized === 'running' ||
    normalized === 'queued' ||
    normalized === 'pending' ||
    normalized === 'flagged'
  ) {
    return 'secondary'
  }
  return 'outline'
}

export function getRunSummaryText(run: EngineRun): string {
  const candidates = [
    run.raw.title,
    run.raw.name,
    run.raw.summary,
    run.raw.query,
    run.raw.grant_name,
    run.raw.catalog_name,
    run.raw.vault_name,
    run.raw.workspace_name,
    run.raw.benchmark_name,
    run.raw.room_id,
    run.raw.dashboard_id,
    run.raw.report_title,
    run.raw.flag_key,
    run.raw.topic,
    run.raw.episode_title,
  ]
  const textParts = candidates.filter(
    (v): v is string => typeof v === 'string' && v.trim().length > 0
  )
  if (textParts.length > 0) {
    return `${run.id} ${run.status} ${textParts.join(' ')}`
  }
  try {
    return `${run.id} ${run.status} ${JSON.stringify(run.raw)}`
  } catch {
    return `${run.id} ${run.status}`
  }
}
