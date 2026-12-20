'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch5EngineId =
  | 'R41-F21'
  | 'R41-F22'
  | 'R41-F23'
  | 'R41-F24'
  | 'R41-F25'

export const BATCH5_ENGINES: readonly EngineConfig<Batch5EngineId>[] = [
  {
    id: 'R41-F21',
    shortLabel: 'R41-F21 Edge Caching',
    name: 'Edge Caching & Streaming Latency Optimization',
    description:
      'Singleflight LRU edge caching benchmarks, p95 latency tracking, and request coalescing optimization.',
    route: '/api/v2/adv_notebook/edge-caching-streaming-latency-optimization',
    defaultPayload: {
      benchmark_name: 'edge-singleflight-q4',
      cache_strategy: 'singleflight_lru',
      ttl_seconds: 120,
      baseline_p95_ms: 420.0,
      observed_p95_ms: 190.0,
      coalesced_requests: 64,
      total_requests: 200,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      observed_p95_ms: 155.0,
      status_override: 'optimized',
    },
  },
  {
    id: 'R41-F22',
    shortLabel: 'R41-F22 CRDT Co-Editing',
    name: 'R11 CRDT Multiplayer Co-Editing & Presence',
    description:
      'Conflict-free replicated data type state-vector synchronization, delta operation merging, and live peer presence.',
    route: '/api/v2/adv_notebook/r11-crdt-multiplayer-co-editing-presence',
    defaultPayload: {
      room_id: 'research-room-alpha',
      document_id: 'doc-synthesis-01',
      state_vector: { 'peer-a': 4, 'peer-b': 2 },
      delta_ops: [
        {
          op_id: 'op-1',
          peer_id: 'peer-a',
          clock: 5,
          payload: 'Added citation [1]',
        },
      ],
      active_peers: ['peer-a', 'peer-b'],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      incoming_state_vector: { 'peer-b': 4 },
      add_peers: ['peer-c'],
    },
  },
  {
    id: 'R41-F23',
    shortLabel: 'R41-F23 Embedded Analytics',
    name: 'R37 Embedded Analytics & Executive Dashboards',
    description:
      'Scheduled executive KPI dashboards with scoped viewer permissions, embed TTL enforcement, and token rotation.',
    route: '/api/v2/adv_notebook/r37-embedded-analytics-executive-dashboards',
    defaultPayload: {
      dashboard_id: 'exec-q4-kpi',
      dashboard_title: 'Executive Research Velocity',
      schedule_cron: '0 8 * * 1',
      embed_ttl_seconds: 300,
      widget_ids: ['w-latency', 'w-citations'],
      viewer_scopes: ['bi:read'],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      rotate_embed_token: true,
      embed_ttl_seconds: 600,
    },
  },
  {
    id: 'R41-F24',
    shortLabel: 'R41-F24 PDF Report Export',
    name: 'R01 Deterministic PDF & Branded Report Export',
    description:
      'Deterministic PDF/A-2b branded intelligence brief generation with structured markdown sections and citation links.',
    route: '/api/v2/adv_notebook/r01-deterministic-pdf-branded-report-export',
    defaultPayload: {
      report_title: 'Q4 Strategic Intelligence Brief',
      template_theme: 'executive_brief',
      pdf_standard: 'PDF/A-2b',
      sections: [
        {
          heading: 'Executive Summary',
          body_markdown: 'Verified findings across 42 sources.',
          citation_ids: ['cit-1'],
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'rendered',
    },
  },
  {
    id: 'R41-F25',
    shortLabel: 'R41-F25 Feature Flags SDK',
    name: 'R16 Feature Flags & Controlled Rollout SDK',
    description:
      'Percentage-based controlled rollouts, variant targeting, environment scoping, and instant kill-switch overrides.',
    route: '/api/v2/adv_notebook/r16-feature-flags-controlled-rollout-sdk',
    defaultPayload: {
      flag_key: 'hybrid_graph_rag_v2',
      subject_key: 'workspace-42',
      rollout_pct: 50.0,
      variants: ['control', 'treatment'],
      kill_switch: false,
      environment: 'prod',
    },
    defaultUpdatePatch: {
      expected_version: 1,
      rollout_pct: 100.0,
      kill_switch: false,
    },
  },
] as const

export function Batch5StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={5}
      title="Batch 5 · Performance, Analytics, Reports & Rollouts (R41-F21 – R41-F25)"
      subtitle="Edge caching benchmarks, CRDT co-editing presence, embedded analytics, PDF/A-2b exports, and feature flags."
      engines={BATCH5_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
