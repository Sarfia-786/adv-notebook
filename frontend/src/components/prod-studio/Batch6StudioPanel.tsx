'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch6EngineId =
  | 'R41-F26'
  | 'R41-F27'
  | 'R41-F28'
  | 'R41-F29'
  | 'R41-F30'

export const BATCH6_ENGINES: readonly EngineConfig<Batch6EngineId>[] = [
  {
    id: 'R41-F26',
    shortLabel: 'R41-F26 Email Edge Pipe',
    name: 'R25 Branded Email Edge & Inbound Reply Pipe',
    description:
      'DKIM-signed outbound digest delivery, MTA-STS enforcement, and inbound reply thread ingestion.',
    route: '/api/v2/adv_notebook/r25-branded-email-edge-inbound-reply-pipe',
    defaultPayload: {
      sender_domain: 'mail.strataiq.example',
      recipient_email: 'research@partner.example',
      subject: 'Q4 Synthesis Digest',
      body_text: 'Attached is the grounded brief.',
      dkim_selector: 's2026',
      mta_sts_mode: 'enforce',
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'delivered',
    },
  },
  {
    id: 'R41-F27',
    shortLabel: 'R41-F27 SSO/SCIM Audit',
    name: 'SSO (SAML/OIDC), SCIM & Immutable Audit Log',
    description:
      'Federated identity provider syncing, SCIM group membership reconciliation, ReBAC bindings, and tamper-evident audit logs.',
    route: '/api/v2/adv_notebook/sso-saml-oidc-scim-immutable-audit-log',
    defaultPayload: {
      idp_protocol: 'oidc',
      issuer_url: 'https://idp.strataiq.example/oauth2/default',
      scim_group_id: 'grp-research-leads',
      member_ids: ['user:alice', 'user:bob'],
      target_resource: 'notebook:q4-deal-room',
      rebac_relation: 'editor',
    },
    defaultUpdatePatch: {
      expected_version: 1,
      add_members: ['user:carol'],
      status_override: 'synced',
    },
  },
  {
    id: 'R41-F28',
    shortLabel: 'R41-F28 LightRAG Multi-Hop',
    name: 'R42 LightRAG Multi-Hop Context Enrichment',
    description:
      'Knowledge-graph multi-hop neighborhood traversal with DAG cycle enforcement and weighted edge ranking.',
    route: '/api/v2/adv_notebook/r42-lightrag-multi-hop-context-enrichment',
    defaultPayload: {
      graph_name: 'biotech-kg-q4',
      seed_entity: 'CRISPR-Cas9',
      max_hops: 2,
      enforce_dag: true,
      edges: [
        {
          source_entity: 'CRISPR-Cas9',
          target_entity: 'BaseEditing',
          relation: 'evolves_into',
          weight: 0.9,
        },
        {
          source_entity: 'BaseEditing',
          target_entity: 'ClinicalTrial-04',
          relation: 'evaluated_in',
          weight: 0.85,
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      max_hops: 3,
      status_override: 'enriched',
    },
  },
  {
    id: 'R41-F29',
    shortLabel: 'R41-F29 Voice & TTS',
    name: 'R02 Multilingual TTS & R10 Voice Command Mode',
    description:
      'Low-latency Opus 24kHz multilingual speech synthesis, VAD threshold tuning, and hands-free voice command routing.',
    route: '/api/v2/adv_notebook/r02-multilingual-tts-r10-voice-command-mode',
    defaultPayload: {
      session_name: 'multilingual-brief-es',
      locale: 'es-ES',
      codec: 'opus_24khz',
      vad_threshold: 0.55,
      transcript_text: 'Summarize the top three findings and jump to page four.',
      command_mode_enabled: true,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      locale: 'fr-FR',
      status_override: 'completed',
    },
  },
  {
    id: 'R41-F30',
    shortLabel: 'R41-F30 Neural OCR',
    name: 'R34 Neural OCR & R43 Attachment Ingestion',
    description:
      'Bounding-box neural OCR token extraction, confidence scoring, and structured table header parsing for uploaded attachments.',
    route: '/api/v2/adv_notebook/r34-neural-ocr-r43-attachment-ingestion',
    defaultPayload: {
      attachment_name: 'q4-filing.pdf',
      mime_type: 'application/pdf',
      page_count: 12,
      words: [
        {
          text: 'Revenue',
          page: 1,
          bbox: [0.1, 0.2, 0.3, 0.25],
          confidence: 0.94,
        },
        {
          text: '$42M',
          page: 1,
          bbox: [0.35, 0.2, 0.5, 0.25],
          confidence: 0.91,
        },
      ],
      table_headers: ['Metric', 'Q4'],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'extracted',
    },
  },
] as const

export function Batch6StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={6}
      title="Batch 6 · Email Edge, SSO/SCIM, LightRAG & OCR (R41-F26 – R41-F30)"
      subtitle="DKIM/MTA-STS email pipe, SAML/OIDC/SCIM audit log, LightRAG multi-hop graphs, multilingual TTS, and neural OCR."
      engines={BATCH6_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
