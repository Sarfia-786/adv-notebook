'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch3EngineId =
  | 'R41-F11'
  | 'R41-F12'
  | 'R41-F13'
  | 'R41-F14'
  | 'R41-F15'

export const BATCH3_ENGINES: readonly EngineConfig<Batch3EngineId>[] = [
  {
    id: 'R41-F11',
    shortLabel: 'R41-F11 Telemetry & Metering',
    name: 'R07 Telemetry, Error & Usage Metering Hook',
    description:
      'Structured OpenTelemetry span emission, error classification, and per-tenant token and query usage metering.',
    route: '/api/v2/adv_notebook/r07-telemetry-error-usage-metering-hook',
    defaultPayload: {
      window_name: 'Ingestion',
      spans: [
        {
          span_id: 'source-read',
          operation: 'ingest',
          duration_ms: 420
        }
      ]
    },
    defaultUpdatePatch: {
      status_override: 'sealed'
    },
  },
  {
    id: 'R41-F12',
    shortLabel: 'R41-F12 Typed MCP Server',
    name: 'Typed MCP Server & Tool-Schema Contract',
    description:
      'Strongly-typed Model Context Protocol (MCP) server registry with strict JSON Schema validation and contract enforcement.',
    route: '/api/v2/adv_notebook/typed-mcp-server-tool-schema-contract',
    defaultPayload: {
      tool_name: 'notebook_search',
      required_capability: 'notes:read',
      granted_capabilities: [
        'notes:read'
      ]
    },
    defaultUpdatePatch: {
      approval_decision: 'rejected'
    },
  },
  {
    id: 'R41-F13',
    shortLabel: 'R41-F13 CloudEvents Bridge',
    name: 'R03 CloudEvents & Durable Workflow Bridge',
    description:
      'CloudEvents 1.0 event ingestion and durable workflow orchestration bridge with retry policies and dead-letter routing.',
    route: '/api/v2/adv_notebook/r03-cloudevents-durable-workflow-bridge',
    defaultPayload: {
      workflow_id: 'ingestion',
      events: [
        {
          event_type: 'notebook.source.added',
          source: 'urn:adv:notebook'
        }
      ]
    },
    defaultUpdatePatch: {
      status_override: 'dispatched'
    },
  },
  {
    id: 'R41-F14',
    shortLabel: 'R41-F14 Hybrid Search',
    name: 'R24 Hybrid Lexical-Vector Search Adapter',
    description:
      'Reciprocal rank fusion (RRF) adapter combining BM25 lexical matching with dense vector retrieval and optional reranking.',
    route: '/api/v2/adv_notebook/r24-hybrid-lexical-vector-search-adapter',
    defaultPayload: {
      query: 'Methods',
      candidates: [
        {
          doc_id: 'review',
          title: 'Review of methods'
        }
      ]
    },
    defaultUpdatePatch: {
      checkpoint_cursor: 'page-2'
    },
  },
  {
    id: 'R41-F15',
    shortLabel: 'R41-F15 CI Suite',
    name: 'Automated Contract, Load & Regression CI Suite',
    description:
      'Automated OpenAPI contract validation, load latency budgeting, and golden regression verification pipeline.',
    route: '/api/v2/adv_notebook/automated-contract-load-regression-ci-suite',
    defaultPayload: {
      commit_sha: '92e8774ad18ad669652442f11e9fc8b3d2d1565a',
      branch: 'main',
      checks: [
        {
          suite_name: 'integration',
          passed: 4,
          failed: 0,
          skipped: 0,
          p95_latency_ms: 420
        }
      ]
    },
    defaultUpdatePatch: {
      notes: 'Reviewed CI results'
    },
  },
] as const

export function Batch3StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={3}
      title="Batch 3 · Telemetry, MCP & Search Infrastructure (R41-F11 – R41-F15)"
      subtitle="OpenTelemetry metering, typed MCP server contracts, CloudEvents workflow bridge, hybrid RRF search, and CI suites."
      engines={BATCH3_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
