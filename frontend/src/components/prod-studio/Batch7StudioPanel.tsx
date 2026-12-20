'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch7EngineId =
  | 'R41-F31'
  | 'R41-F32'
  | 'R41-F33'
  | 'R41-F34'
  | 'R41-F35'

export const BATCH7_ENGINES: readonly EngineConfig<Batch7EngineId>[] = [
  {
    id: 'R41-F31',
    shortLabel: 'R41-F31 Sovereign Bundle',
    name: 'Air-Gapped Sovereign Docker/Helm Bundle',
    description:
      'Signed air-gapped container digests, Helm chart bundle packaging, and sovereign cluster boot verification.',
    route: '/api/v2/adv_notebook/air-gapped-sovereign-docker-helm-bundle',
    defaultPayload: {
      release_version: '2.4.0',
      target_cluster: 'eu-sovereign-01',
      air_gapped: true,
      boot_time_seconds: 54.0,
      image_digests: ['sha256:' + 'a'.repeat(64)],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'reconciled',
    },
  },
  {
    id: 'R41-F32',
    shortLabel: 'R41-F32 Plugin Runtime',
    name: 'Sandboxed Plugin Marketplace & Hook Runtime',
    description:
      'Capability-scoped plugin execution, lifecycle hook dispatching, and cold-start sandbox telemetry.',
    route: '/api/v2/adv_notebook/sandboxed-plugin-marketplace-hook-runtime',
    defaultPayload: {
      plugin_id: 'citation-exporter',
      plugin_version: '1.2.0',
      hook_event: 'on_export',
      capabilities: ['read:notebook', 'emit:event'],
      cold_start_ms: 12.5,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'suspended',
    },
  },
  {
    id: 'R41-F33',
    shortLabel: 'R41-F33 i18n & RTL Pack',
    name: 'Full i18n, RTL & Regional Compliance Pack',
    description:
      'Locale message bundle validation, RTL rendering metadata, fallback resolution, and regional compliance regimes.',
    route: '/api/v2/adv_notebook/full-i18n-rtl-regional-compliance-pack',
    defaultPayload: {
      locale: 'ar-SA',
      compliance_regime: 'gdpr',
      messages: {
        greeting: 'مرحبا {name}',
        export_cta: 'تصدير التقرير',
      },
      fallback_locale: 'en-US',
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'published',
    },
  },
  {
    id: 'R41-F34',
    shortLabel: 'R41-F34 Offline PWA',
    name: 'Offline-First Responsive PWA & Push Alerts',
    description:
      'OPFS-backed offline mutation queueing, cursor reconciliation, and responsive Lighthouse score tracking.',
    route: '/api/v2/adv_notebook/offline-first-responsive-pwa-push-alerts',
    defaultPayload: {
      device_id: 'ipad-pro-01',
      storage_engine: 'opfs',
      last_cursor: 10,
      queued_mutations: [
        {
          mutation_id: 'm-11',
          entity_id: 'note:42',
          op: 'upsert',
          client_seq: 11,
        },
      ],
      lighthouse_score: 98,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'synced',
    },
  },
  {
    id: 'R41-F35',
    shortLabel: 'R41-F35 Domain Agent v2',
    name: 'Self-Optimizing Autonomous Domain Agent v2',
    description:
      'Multi-step DAG planning, sandboxed agent spin-up telemetry, and autonomous goal execution tracking.',
    route: '/api/v2/adv_notebook/self-optimizing-autonomous-domain-agent-v2',
    defaultPayload: {
      agent_name: 'diligence-planner-v2',
      goal: 'Synthesize Q4 filings into risk matrix',
      max_steps: 8,
      sandbox_spinup_ms: 420.0,
      plan_steps: [
        {
          step_id: 's1',
          action: 'Ingest filings',
          depends_on: [],
        },
        {
          step_id: 's2',
          action: 'Score risks',
          depends_on: ['s1'],
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
] as const

export function Batch7StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={7}
      title="Batch 7 · Sovereign, Plugins, i18n, PWA & Agent v2 (R41-F31 – R41-F35)"
      subtitle="Air-gapped Helm bundle, sandboxed plugins, RTL/i18n compliance pack, offline-first PWA, and autonomous domain agent v2."
      engines={BATCH7_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
