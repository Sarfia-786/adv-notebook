'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch2EngineId =
  | 'R41-F06'
  | 'R41-F07'
  | 'R41-F08'
  | 'R41-F09'
  | 'R41-F10'

const BATCH2_ENGINES: readonly EngineConfig<Batch2EngineId>[] = [
  {
    id: 'R41-F06',
    shortLabel: 'R41-F06 CRDT Notes',
    name: 'R11 CRDT Multiplayer Research Notes',
    description:
      'Conflict-free replicated data type (CRDT) collaborative research notes with vector-clock synchronization.',
    route: '/api/v2/adv_notebook/r11-crdt-multiplayer-research-notes',
    defaultPayload: {
      title: 'Collaborative Architecture Review Notes',
      notebook_id: 'nb_core_research',
      crdt_engine: 'yjs_v13',
      document_key: 'doc_r11_multiplayer_notes_01',
      participants: ['editor_alice', 'editor_bob'],
      initial_markdown:
        '# Research Synthesis\n- Capture CRDT merge invariants\n- Verify offline reconnect convergence',
      snapshot_interval_seconds: 30,
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
    },
  },
  {
    id: 'R41-F07',
    shortLabel: 'R41-F07 Evidence Matrix',
    name: 'Structured Literature Evidence Matrix',
    description:
      'Structured extraction of study cohorts, methodologies, primary findings, and bias assessments across sources.',
    route: '/api/v2/adv_notebook/structured-literature-evidence-matrix',
    defaultPayload: {
      title: 'Clinical RAG Benchmark Evidence Matrix',
      notebook_id: 'nb_literature_review',
      source_document_ids: ['paper_2025_rag_eval', 'paper_2026_grounding_bench'],
      columns: [
        'study_design',
        'sample_size',
        'primary_metric',
        'key_finding',
        'risk_of_bias',
      ],
      citation_required: true,
      min_confidence: 0.85,
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
    },
  },
  {
    id: 'R41-F08',
    shortLabel: 'R41-F08 Sync & MCP',
    name: 'Zotero/Obsidian/Notion Sync & MCP API',
    description:
      'Bidirectional synchronization for Zotero, Obsidian, and Notion workspaces exposed via MCP endpoints.',
    route: '/api/v2/adv_notebook/zotero-obsidian-notion-sync-mcp-api',
    defaultPayload: {
      title: 'Bidirectional Zotero & Obsidian Vault Sync',
      notebook_id: 'nb_core_research',
      connectors: ['zotero', 'obsidian', 'notion'],
      sync_direction: 'bidirectional',
      conflict_resolution: 'last_write_wins_with_audit',
      mcp_expose_tools: true,
      include_attachments: false,
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
    },
  },
  {
    id: 'R41-F09',
    shortLabel: 'R41-F09 ReBAC & Isolation',
    name: 'R22 Authzed ReBAC & Tenant Isolation',
    description:
      'Relationship-based access control (ReBAC) authorization checks and strict multi-tenant boundary enforcement.',
    route: '/api/v2/adv_notebook/r22-authzed-rebac-tenant-isolation',
    defaultPayload: {
      title: 'Workspace Tenant Isolation Policy Audit',
      tenant_id: 'tenant_enterprise_01',
      resource_type: 'notebook',
      resource_id: 'nb_core_research',
      subject_relation: 'editor',
      enforce_row_level_isolation: true,
      consistency_mode: 'at_least_as_fresh',
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
    },
  },
  {
    id: 'R41-F10',
    shortLabel: 'R41-F10 AI Router & DLP',
    name: 'R38 Unified AI Router & DLP Guardrails',
    description:
      'Policy-aware multi-model AI routing with real-time PII/secret redaction and DLP egress guardrails.',
    route: '/api/v2/adv_notebook/r38-unified-ai-router-dlp-guardrails',
    defaultPayload: {
      title: 'DLP-Protected Research Summarization Route',
      routing_policy: 'cost_latency_balanced',
      preferred_tiers: ['local_vllm', 'managed_frontier'],
      dlp_rules: ['pii_redact', 'secrets_block', 'hipaa_phi_mask'],
      max_tokens: 2048,
      fallback_enabled: true,
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
    },
  },
] as const

export function Batch2StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={2}
      title="Batch 2 · Collaboration, Sync & Security (R41-F06 – R41-F10)"
      subtitle="CRDT notes, literature evidence matrices, Zotero/Obsidian/Notion sync, ReBAC tenant isolation, and AI Router DLP guardrails."
      engines={BATCH2_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
