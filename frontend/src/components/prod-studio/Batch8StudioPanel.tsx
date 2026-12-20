'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch8EngineId =
  | 'R41-F36'
  | 'R41-F37'
  | 'R41-F38'
  | 'R41-F39'
  | 'R41-F40'

export const BATCH8_ENGINES: readonly EngineConfig<Batch8EngineId>[] = [
  {
    id: 'R41-F36',
    shortLabel: 'R41-F36 Geo-Replication',
    name: 'Active-Active Multi-Region Geo-Replication',
    description:
      'CRDT active-active multi-region state replication, replica topology verification, and edge TTFB latency tracking.',
    route: '/api/v2/adv_notebook/active-active-multi-region-geo-replication',
    defaultPayload: {
      home_region: 'eu-central-1',
      replica_regions: ['us-east-1', 'ap-south-1'],
      consistency_mode: 'crdt_active_active',
      edge_ttfb_ms: 42.0,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'replicated',
    },
  },
  {
    id: 'R41-F37',
    shortLabel: 'R41-F37 Federated Sharing',
    name: 'Cross-Org Federated Sharing & Data Marketplace',
    description:
      'Cross-organization handshake negotiation, scoped dataset/citation capability grants, and federation endpoint telemetry.',
    route: '/api/v2/adv_notebook/cross-org-federated-sharing-data-marketplace',
    defaultPayload: {
      partner_org_id: 'org-partner-acme',
      partner_endpoint_url: 'https://federation.partner.example/v1/handshake',
      shared_capabilities: ['read:dataset', 'verify:citations'],
      negotiation_ms: 19.5,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'active',
    },
  },
  {
    id: 'R41-F38',
    shortLabel: 'R41-F38 Standalone Web',
    name: 'Standalone Web Application',
    description:
      'Standalone browser application session state, DTCG theme tokens, pane layout preferences, and Core Web Vitals telemetry.',
    route: '/api/v2/adv_notebook/standalone-web-application',
    defaultPayload: {
      user_id: 'user-lead-01',
      active_route: '/notebooks',
      theme_token: 'dtcg-dark',
      lcp_ms: 680.0,
      cls_score: 0.02,
      inp_ms: 48.0,
      standalone_mode: true,
      prefs: {
        paneLayout: '3-pane',
      },
    },
    defaultUpdatePatch: {
      expected_version: 1,
      theme_token: 'dtcg-light',
      status_override: 'active',
    },
  },
  {
    id: 'R41-F39',
    shortLabel: 'R41-F39 Standalone Desktop',
    name: 'Standalone Desktop Application',
    description:
      'Air-gapped desktop vault sync, OS keychain backing, pending operation reconciliation, and cold-launch/RAM budgets.',
    route: '/api/v2/adv_notebook/standalone-desktop-application',
    defaultPayload: {
      device_id: 'macbook-pro-m4',
      os_platform: 'macos',
      last_seq: 12,
      air_gapped_mode: true,
      keychain_backed: true,
      cold_launch_ms: 920.0,
      idle_ram_mb: 132.0,
      pending_ops: [
        {
          op_id: 'op-13',
          vault_path: 'notebooks/q4.md',
          op_type: 'index',
          local_seq: 13,
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'synced',
    },
  },
  {
    id: 'R41-F40',
    shortLabel: 'R41-F40 Platform Integration',
    name: 'Final Platform Integration',
    description:
      'P6-StrataIQ cross-repo integration orchestration, Zed token propagation, hop overhead budgets, and standalone fallback drills.',
    route: '/api/v2/adv_notebook/final-platform-integration',
    defaultPayload: {
      platform_id: 'P6-StrataIQ',
      participating_repos: ['R07', 'R16', 'R24', 'R37', 'R41', 'R42'],
      zed_token: 'zed_tok_wave1_001',
      standalone_fallback_enabled: true,
      hop_overhead_ms: 14.0,
      fallback_budget_ms: 250.0,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'standalone_fallback',
    },
  },
] as const

export function Batch8StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={8}
      title="Batch 8 · Geo-Replication, Federation & Standalone Apps (R41-F36 – R41-F40)"
      subtitle="Multi-region replication, cross-org federation, standalone web/desktop apps, and P6-StrataIQ platform integration."
      engines={BATCH8_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
