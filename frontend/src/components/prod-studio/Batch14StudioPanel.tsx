'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch14EngineId =
  | 'R41-F66'
  | 'R41-F67'
  | 'R41-F68'
  | 'R41-F69'
  | 'R41-F70'

export const BATCH14_ENGINES: readonly EngineConfig<Batch14EngineId>[] = [
  {
    id: 'R41-F66',
    shortLabel: 'R41-F66 Peer Review Queue',
    name: 'Annotated Team Peer-Review & Fact-Check Sign-Off Queue',
    description:
      'Manages structured peer-review queues with inline annotations, claim-level fact-check verification, SLA tracking, and formal sign-off gates.',
    route:
      '/api/v2/adv_notebook/annotated-team-peer-review-fact-check-sign-off-queue',
    defaultPayload: {
      title: 'Editorial review'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
    },
  },
  {
    id: 'R41-F67',
    shortLabel: 'R41-F67 Chat Escalation Sync',
    name: 'R08 Enterprise Chat Escalation & One-Click Sync',
    description:
      'Escalates contested research findings to enterprise chat channels with one-click thread sync, citation cards, and bidirectional resolution status.',
    route:
      '/api/v2/adv_notebook/r08-enterprise-chat-escalation-one-click-sync',
    defaultPayload: {
      chat_thread_id: 'evidence-review',
      inherited_acl_roles: [
        'viewer'
      ]
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
    },
  },
  {
    id: 'R41-F68',
    shortLabel: 'R41-F68 Air-Gapped Mode',
    name: 'Sovereign Air-Gapped Open-Weight Local Mode',
    description:
      'Executes retrieval, synthesis, and citation verification strictly offline using pinned open-weight local models with zero outbound egress.',
    route:
      '/api/v2/adv_notebook/sovereign-air-gapped-open-weight-local-mode',
    defaultPayload: {
      title: 'Offline research',
      model_name: 'Mistral 7B',
      weight_license: 'Apache-2.0'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
    },
  },
  {
    id: 'R41-F69',
    shortLabel: 'R41-F69 Encrypted Vaults',
    name: 'R08 End-to-End Encrypted Private Research Vaults',
    description:
      'Secures sensitive research notebooks inside end-to-end encrypted vaults with envelope key rotation, zero-knowledge indexing, and scoped device leases.',
    route:
      '/api/v2/adv_notebook/r08-end-to-end-encrypted-private-research-vaults',
    defaultPayload: {
      vault_name: 'Private research',
      ciphertext_b64: 'kuh3StGK1mllJELxHp/Is9LRVlrm7zTf+6wUElEIv5A=',
      nonce_b64: 'kuh3StGK1mllJELx',
      key_id: 'research-v1'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
    },
  },
  {
    id: 'R41-F70',
    shortLabel: 'R41-F70 PII/PHI Redaction',
    name: 'Automated PII & PHI Redaction Before Cloud Synthesis',
    description:
      'Detects and reversibly tokenizes or masks PII and PHI entities prior to cloud model synthesis, enforcing policy thresholds and auditable redaction manifests.',
    route:
      '/api/v2/adv_notebook/automated-pii-phi-redaction-before-cloud-synthesis',
    defaultPayload: {
      policy_name: 'External provider',
      sample_text: 'Review correspondence before export.'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
    },
  },
] as const

export function Batch14StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={14}
      title="Batch 14 · Review Queues, Chat Sync, Air-Gap, Vaults & Redaction (R41-F66 – R41-F70)"
      subtitle="Annotated team peer-review and fact-check sign-off queues, R08 enterprise chat escalation one-click sync, sovereign air-gapped open-weight local mode, R08 end-to-end encrypted private research vaults, and automated PII/PHI redaction before cloud synthesis."
      engines={BATCH14_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
