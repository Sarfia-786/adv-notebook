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

const BATCH3_ENGINES: readonly EngineConfig<Batch3EngineId>[] = [
  {
    id: 'R41-F11',
    shortLabel: 'R41-F11 Telemetry & Metering',
    name: 'R07 Telemetry, Error & Usage Metering Hook',
    description:
      'Structured OpenTelemetry span emission, error classification, and per-tenant token and query usage metering.',
    route: '/api/v2/adv_notebook/r07-telemetry-error-usage-metering-hook',
    defaultPayload: {
      title: 'OpenTelemetry & Token Metering Capture',
      service_name: 'adv_notebook_api',
      meter_namespace: 'r07.usage.metering',
      capture_spans: true,
      capture_errors: true,
      usage_dimensions: [
        'prompt_tokens',
        'completion_tokens',
        'vector_queries',
        'storage_bytes',
      ],
      export_interval_seconds: 15,
      sample_rate: 1.0,
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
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
      title: 'AdvNotebook MCP Tool Schema Contract Verification',
      server_name: 'adv-notebook-mcp',
      protocol_version: '2025-03-26',
      transport: 'streamable_http',
      strict_json_schema: true,
      exposed_tools: [
        'notebook.search_hybrid',
        'notebook.create_note',
        'notebook.list_citations',
      ],
      max_payload_bytes: 262144,
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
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
      title: 'Durable Workflow CloudEvents 1.0 Dispatch',
      workflow_name: 'adv_notebook_synthesis_pipeline',
      cloudevents_specversion: '1.0',
      event_source: '/adv_notebook/r03/bridge',
      event_types: [
        'com.advnotebook.run.created',
        'com.advnotebook.run.completed',
      ],
      retry_policy: {
        max_attempts: 5,
        initial_backoff_ms: 500,
        max_backoff_ms: 30000,
      },
      dead_letter_topic: 'adv_notebook.workflow.dlq',
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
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
      title: 'BM25 + Dense Vector RRF Hybrid Query',
      notebook_id: 'nb_core_research',
      query: 'optimistic locking and CRDT convergence invariants',
      lexical_weight: 0.4,
      vector_weight: 0.6,
      fusion_strategy: 'reciprocal_rank_fusion',
      top_k: 10,
      rerank_enabled: true,
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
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
      title: 'Nightly Contract, Load & Regression Gate',
      target_env: 'staging',
      suites: ['openapi_contract', 'k6_load_profile', 'golden_regression'],
      target_rps: 50,
      p95_latency_budget_ms: 250,
      max_error_rate: 0.005,
      fail_fast: false,
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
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
