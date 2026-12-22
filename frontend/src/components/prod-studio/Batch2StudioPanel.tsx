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

export const BATCH2_ENGINES: readonly EngineConfig<Batch2EngineId>[] = [
  {
    id: 'R41-F06',
    shortLabel: 'R41-F06 CRDT Notes',
    name: 'R11 CRDT Multiplayer Research Notes',
    description:
      'Conflict-free replicated data type (CRDT) collaborative research notes with vector-clock synchronization.',
    route: '/api/v2/adv_notebook/r11-crdt-multiplayer-research-notes',
    defaultPayload: {
      notebook_id: 'literature',
      query: 'Which studies replicate?',
      operations: [
        {
          block_id: 'intro',
          actor_id: 'researcher',
          lamport_ts: 1,
          content: 'Research overview'
        }
      ]
    },
    defaultUpdatePatch: {
      operations: [
        {
          block_id: 'intro',
          actor_id: 'researcher',
          lamport_ts: 2,
          content: 'Updated overview'
        }
      ]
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
      matrix_title: 'Replication evidence',
      columns: [
        'result',
        'year'
      ],
      cells: [
        {
          source_id: 'review',
          column_key: 'result',
          claim: 'Replication succeeded',
          supporting_quote: 'Replicated at both sites'
        }
      ]
    },
    defaultUpdatePatch: {
      status_override: 'archived'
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
      connector: 'zotero',
      capabilities: [
        'read_notes'
      ],
      items: [
        {
          external_id: 'review',
          title: 'Research brief',
          content_sha256: '92e8774ad18ad669652442f11e9fc8b3d2d1565ae6ef34dffbac14125108bf90'
        }
      ]
    },
    defaultUpdatePatch: {
      status_override: 'archived'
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
      resource_type: 'notebook',
      resource_id: 'literature',
      permission: 'read',
      subject_id: 'researcher',
      tuples: [
        {
          resource_type: 'notebook',
          resource_id: 'literature',
          relation: 'owner',
          subject_id: 'researcher'
        }
      ]
    },
    defaultUpdatePatch: {
      tuples: [
        {
          resource_type: 'notebook',
          resource_id: 'literature',
          relation: 'owner',
          subject_id: 'researcher'
        }
      ]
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
      prompt_text: 'Summarize the review',
      candidates: [
        {
          provider: 'ollama',
          model_id: 'llama3.2',
          cost_per_1k_usd: 0.01,
          p95_latency_ms: 450,
          quality_score: 0.92
        }
      ]
    },
    defaultUpdatePatch: {
      status_override: 'archived'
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
