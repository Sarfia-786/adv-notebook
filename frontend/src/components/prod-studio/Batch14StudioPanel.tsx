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

const BATCH14_ENGINES: readonly EngineConfig<Batch14EngineId>[] = [
  {
    id: 'R41-F66',
    shortLabel: 'R41-F66 Peer Review Queue',
    name: 'Annotated Team Peer-Review & Fact-Check Sign-Off Queue',
    description:
      'Manages structured peer-review queues with inline annotations, claim-level fact-check verification, SLA tracking, and formal sign-off gates.',
    route:
      '/api/v2/adv_notebook/annotated-team-peer-review-fact-check-sign-off-queue',
    defaultPayload: {
      queue_title: 'Q4 AI Governance Brief Sign-Off Queue',
      notebook_id: 'nb-q4-ai-governance',
      require_two_person_signoff: true,
      sla_hours: 24,
      review_items: [
        {
          item_id: 'rev-001',
          claim_id: 'clm-latency-04',
          claim_text:
            'Quantized cross-encoder reranking lowered p95 inference latency by 38% with <0.4% nDCG drop.',
          assigned_reviewer: 'reviewer-priya@example.com',
          review_status: 'pending_fact_check',
          annotations: [
            {
              author: 'alice@example.com',
              note: 'Cross-check staging benchmark appendix B against latest run.',
            },
          ],
          source_citations: [{ source_id: 'strataiq-bench-2026', page: 7 }],
        },
        {
          item_id: 'rev-002',
          claim_id: 'clm-audit-09',
          claim_text:
            'EU AI Act Annex VIII documentation is refreshed semi-annually for Tier-1 vendors.',
          assigned_reviewer: 'legal-counsel@example.com',
          review_status: 'approved',
          annotations: [],
          source_citations: [{ source_id: 'eu-ai-act-policy-v1.3', page: 12 }],
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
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
      sync_title: 'Q4 Vendor Risk Escalation Sync',
      notebook_id: 'nb-q4-ma-diligence',
      chat_provider: 'r08_enterprise_chat',
      target_channel: '#risk-committee-escalations',
      one_click_sync_enabled: true,
      bidirectional_status_sync: true,
      escalation_cards: [
        {
          card_id: 'esc-101',
          severity: 'high',
          summary:
            'Conflicting SLA uptime figures between vendor RFP response and SOC 2 Type II bridge letter.',
          owner_email: 'sec-ops@example.com',
          due_date: '2026-12-23',
          include_citation_preview: true,
          source_citations: [
            { source_id: 'rfp-vendor-a', page: 14 },
            { source_id: 'soc2-bridge-2026', page: 3 },
          ],
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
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
      profile_name: 'EU Sovereign Defense Air-Gap Profile',
      air_gapped_strict: true,
      block_external_egress: true,
      local_model_bundle: {
        generator_model: 'open-weight-70b-instruct-q4',
        embedding_model: 'bge-m3-local-fp16',
        reranker_model: 'bge-reranker-v2-local',
        weights_sha256:
          '9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08',
      },
      data_residency_region: 'eu-central-onprem',
      audit_telemetry_sink: 'local_append_only_jsonl',
      offline_index_path: '/var/lib/adv_notebook/indexes/sovereign-q4',
      verify_signature_on_boot: true,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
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
      vault_name: 'Board M&A Confidential Vault',
      encryption_suite: 'r08_aes_256_gcm_envelope',
      kms_key_alias: 'alias/strataiq-vault-ma-2026',
      zero_knowledge_search_index: true,
      key_rotation_days: 90,
      authorized_principals: [
        {
          principal_id: 'user:cfo@example.com',
          role: 'vault_admin',
          device_attestation_required: true,
        },
        {
          principal_id: 'user:legal-counsel@example.com',
          role: 'vault_reader',
          device_attestation_required: true,
        },
      ],
      protected_notebooks: ['nb-project-aurora', 'nb-q4-ma-diligence'],
      audit_access_events: true,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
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
      pipeline_name: 'HIPAA & GDPR Pre-Synthesis Guardrail',
      enforcement_mode: 'block_on_residual_risk',
      reversible_vault_tokenization: true,
      entity_categories: [
        'SSN',
        'EMAIL',
        'PHONE_NUMBER',
        'MRN',
        'DATE_OF_BIRTH',
        'IBAN',
      ],
      confidence_threshold: 0.85,
      preserve_citation_offsets: true,
      sample_documents: [
        {
          document_id: 'doc-patient-intake-04',
          text: 'Patient Jane Doe (MRN-482910, email jane.doe@example.com) enrolled in Q4 cohort on 2026-10-14.',
        },
      ],
      emit_redaction_manifest: true,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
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
