'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch4EngineId =
  | 'R41-F16'
  | 'R41-F17'
  | 'R41-F18'
  | 'R41-F19'
  | 'R41-F20'

export const BATCH4_ENGINES: readonly EngineConfig<Batch4EngineId>[] = [
  {
    id: 'R41-F16',
    shortLabel: 'R41-F16 Frozen SDKs',
    name: 'Frozen v1.0 OpenAPI & gRPC Typed Client SDKs',
    description:
      'Versioned v1.0 OpenAPI and gRPC typed client SDK grant provisioning, scope enforcement, and key rotation.',
    route: '/api/v2/adv_notebook/frozen-v1-0-openapi-grpc-typed-client-sdks',
    defaultPayload: {
      grant_name: 'prod-sdk-v1-client',
      contract_semver: '1.0.0',
      sdk_targets: ['python', 'typescript'],
      scopes: ['notebooks:read', 'sources:write'],
      expires_in_days: 90,
      openapi_spec_summary: { paths: 42, schemas: 18 },
    },
    defaultUpdatePatch: {
      expected_version: 1,
      rotate_key: true,
      status_override: 'active',
    },
  },
  {
    id: 'R41-F17',
    shortLabel: 'R41-F17 Partitioning & Backup',
    name: 'Postgres & Object-Store Partitioning & Backup',
    description:
      'Tenant-aware PostgreSQL shard partitioning, time-bucket lifecycle retention, and incremental object-store backup verification.',
    route: '/api/v2/adv_notebook/postgres-object-store-partitioning-backup',
    defaultPayload: {
      catalog_name: 'q4-tenant-partitions',
      shard_count: 16,
      time_bucket: '2026-12',
      retention_days: 365,
      object_store_uri: 'https://backups.example.com/adv-notebook/q4',
      backup_mode: 'incremental',
      estimated_rows: 2500000,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'verified',
      retention_days: 730,
    },
  },
  {
    id: 'R41-F18',
    shortLabel: 'R41-F18 Zero-Knowledge Vault',
    name: 'R08 Zero-Knowledge E2EE Sensitive Vault Mode',
    description:
      'End-to-end encrypted sensitive vault provisioning with key-epoch rotation, principal ACLs, and plaintext downgrade prevention.',
    route: '/api/v2/adv_notebook/r08-zero-knowledge-e2ee-sensitive-vault-mode',
    defaultPayload: {
      vault_name: 'mna-diligence-vault',
      classification: 'restricted',
      key_epoch: 1,
      plaintext_payload: 'Confidential board synthesis payload',
      allowed_principals: ['user:lead-analyst', 'group:deal-team'],
      allow_plaintext_downgrade: false,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      rotate_key_epoch: true,
      add_principals: ['user:general-counsel'],
    },
  },
  {
    id: 'R41-F19',
    shortLabel: 'R41-F19 Importer & Templates',
    name: 'Zero-Friction Importer & Interactive Templates',
    description:
      'Guided workspace onboarding with zero-friction source import, interactive research templates, and stage progression.',
    route: '/api/v2/adv_notebook/zero-friction-importer-interactive-templates',
    defaultPayload: {
      workspace_name: 'Q4 Research Synthesis',
      template_id: 'academic_lit_review',
      import_source_type: 'markdown',
      item_count: 24,
      completed_steps: ['welcome', 'source_imported'],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      advance_to_stage: 'template_applied',
      add_completed_steps: ['template_applied'],
    },
  },
  {
    id: 'R41-F20',
    shortLabel: 'R41-F20 Stripe Metering & Billing',
    name: 'Stripe Usage Metering & Self-Serve Billing',
    description:
      'Self-serve plan tier management, seat allocation, and Stripe usage-event metering for RAG queries and podcast minutes.',
    route: '/api/v2/adv_notebook/stripe-usage-metering-self-serve-billing',
    defaultPayload: {
      plan_tier: 'pro',
      seat_count: 3,
      billing_period: '2026-12',
      usage_events: [
        { meter_name: 'rag_queries', quantity: 1200, unit_cost_usd: 0.002 },
        { meter_name: 'podcast_minutes', quantity: 45, unit_cost_usd: 0.08 },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      plan_tier: 'team',
      seat_count: 5,
    },
  },
] as const

export function Batch4StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={4}
      title="Batch 4 · SDKs, Vault, Partitioning & Billing (R41-F16 – R41-F20)"
      subtitle="Frozen v1.0 SDKs, Postgres/object-store backups, zero-knowledge E2EE vault, importer templates, and Stripe billing."
      engines={BATCH4_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
