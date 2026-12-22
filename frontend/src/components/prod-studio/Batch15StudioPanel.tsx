'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch15EngineId =
  | 'R41-F71'
  | 'R41-F72'
  | 'R41-F73'
  | 'R41-F74'
  | 'R41-F75'

export const BATCH15_ENGINES: readonly EngineConfig<Batch15EngineId>[] = [
  {
    id: 'R41-F71',
    shortLabel: 'R41-F71 Unified Storage',
    name: 'SurrealDB-to-Postgres/pgvector Unified Storage Option',
    description:
      'Configures dual-mode or unified relational and vector storage migration from SurrealDB to PostgreSQL with pgvector, preserving graph edges, chunk embeddings, and zero-downtime parity checks.',
    route:
      '/api/v2/adv_notebook/surrealdb-to-postgres-pgvector-unified-storage-option',
    defaultPayload: {
      table_name: 'source_embedding'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
    },
  },
  {
    id: 'R41-F72',
    shortLabel: 'R41-F72 Provenance Ledger',
    name: 'Immutable Research Provenance Audit Ledger',
    description:
      'Appends hash-chained, tamper-evident provenance entries covering source ingestion, retrieval snapshots, prompt versions, model digests, and human sign-off events.',
    route:
      '/api/v2/adv_notebook/immutable-research-provenance-audit-ledger',
    defaultPayload: {
      brief_id: 'literature',
      entries: [
        {
          entry_id: 'first',
          prev_hash: '0000000000000000000000000000000000000000000000000000000000000000',
          source_hashes: [
            '92e8774ad18ad669652442f11e9fc8b3d2d1565ae6ef34dffbac14125108bf90'
          ],
          model_id: 'ollama',
          prompt_sha256: '92e8774ad18ad669652442f11e9fc8b3d2d1565ae6ef34dffbac14125108bf90',
          output_sha256: '92e8774ad18ad669652442f11e9fc8b3d2d1565ae6ef34dffbac14125108bf90'
        }
      ]
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
    },
  },
  {
    id: 'R41-F73',
    shortLabel: 'R41-F73 Notebook MCP',
    name: 'Production Research Notebook MCP Server for Agents',
    description:
      'Publishes a scoped, rate-limited Model Context Protocol server exposing notebook search, citation fetch, and structured synthesis tools to authorized enterprise agents.',
    route:
      '/api/v2/adv_notebook/production-research-notebook-mcp-server-for-agents',
    defaultPayload: {
      server_name: 'Research tools'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
    },
  },
  {
    id: 'R41-F74',
    shortLabel: 'R41-F74 Scheduled Briefings',
    name: 'Scheduled Autonomous Research Briefings via R03',
    description:
      'Orchestrates recurring autonomous research digests and delta briefings via the R03 scheduler with freshness checks, citation verification, and multi-channel delivery.',
    route:
      '/api/v2/adv_notebook/scheduled-autonomous-research-briefings-via-r03',
    defaultPayload: {
      title: 'Weekly review',
      cron_expr: '0 9 * * 1'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
    },
  },
  {
    id: 'R41-F75',
    shortLabel: 'R41-F75 R16 Synthesis Evals',
    name: 'R16 Synthesis, Prompt, Chunking & Citation-Mode Evals',
    description:
      'Runs reproducible R16 evaluation matrices across synthesis prompts, chunking strategies, and citation modes to quantify faithfulness, recall, latency, and cost regressions.',
    route:
      '/api/v2/adv_notebook/r16-synthesis-prompt-chunking-citation-mode-evals',
    defaultPayload: {
      title: 'Citation comparison',
      baseline: {
        variant_id: 'base',
        citation_precision: 0.82,
        hallucination_rate: 0.05,
        latency_ms: 520
      },
      candidate: {
        variant_id: 'new',
        citation_precision: 0.9,
        hallucination_rate: 0.03,
        latency_ms: 450
      }
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
    },
  },
] as const

export function Batch15StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={15}
      title="Batch 15 · Storage, Provenance, MCP, Briefings & Evals (R41-F71 – R41-F75)"
      subtitle="SurrealDB-to-Postgres/pgvector unified storage option, immutable research provenance audit ledger, production research notebook MCP server for agents, scheduled autonomous research briefings via R03, and R16 synthesis, prompt, chunking, and citation-mode evals."
      engines={BATCH15_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
