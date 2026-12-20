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

const BATCH15_ENGINES: readonly EngineConfig<Batch15EngineId>[] = [
  {
    id: 'R41-F71',
    shortLabel: 'R41-F71 Unified Storage',
    name: 'SurrealDB-to-Postgres/pgvector Unified Storage Option',
    description:
      'Configures dual-mode or unified relational and vector storage migration from SurrealDB to PostgreSQL with pgvector, preserving graph edges, chunk embeddings, and zero-downtime parity checks.',
    route:
      '/api/v2/adv_notebook/surrealdb-to-postgres-pgvector-unified-storage-option',
    defaultPayload: {
      migration_plan_name: 'Q4 Unified Postgres/pgvector Cutover',
      source_backend: 'surrealdb_v2',
      target_backend: 'postgres_pgvector',
      pgvector_index_type: 'hnsw',
      embedding_dimension: 1536,
      dual_write_enabled: true,
      verify_row_and_vector_parity: true,
      collections: [
        {
          collection_name: 'research_chunks',
          target_table: 'adv_notebook_chunks',
          estimated_rows: 245000,
          distance_metric: 'cosine',
        },
        {
          collection_name: 'citation_edges',
          target_table: 'adv_notebook_citation_edges',
          estimated_rows: 612000,
          distance_metric: 'none',
        },
      ],
      rollback_snapshot_retention_days: 14,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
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
      ledger_name: 'Enterprise Compliance Provenance Ledger',
      notebook_id: 'nb-q4-ai-governance',
      hash_algorithm: 'sha256',
      enable_merkle_anchoring: true,
      retention_policy_days: 2555,
      entries: [
        {
          event_id: 'prov-001',
          event_type: 'source_ingested',
          actor: 'ingestor-svc@strataiq.internal',
          artifact_ref: 'doc://eu-ai-act-policy-v1.3',
          artifact_sha256:
            '2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824',
          previous_hash: '00000000000000000000000000000000',
        },
        {
          event_id: 'prov-002',
          event_type: 'synthesis_signed_off',
          actor: 'reviewer-priya@example.com',
          artifact_ref: 'brief://q4-ai-governance-v4',
          artifact_sha256:
            '486ea46224d1bb4fb680f34f7c9ad96a8f24ec88be73ea8e5a6c65260e9cb8a7',
          previous_hash:
            '2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824',
        },
      ],
      verify_chain_on_write: true,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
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
      server_name: 'adv-notebook-prod-mcp',
      protocol_version: '2025-06-18',
      transport: 'streamable_http',
      auth_mode: 'oauth2_scoped_jwt',
      rate_limit_rpm: 120,
      exposed_tools: [
        {
          tool_name: 'notebook.search_chunks',
          read_only: true,
          required_scope: 'notebook:read',
        },
        {
          tool_name: 'notebook.get_citation_bundle',
          read_only: true,
          required_scope: 'notebook:citations',
        },
        {
          tool_name: 'notebook.append_agent_finding',
          read_only: false,
          required_scope: 'notebook:write',
        },
      ],
      allowed_notebooks: ['nb-q4-ai-governance', 'nb-q4-ma-diligence'],
      emit_audit_events: true,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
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
      schedule_name: 'Weekly Executive AI & Regulatory Briefing',
      notebook_id: 'nb-q4-ai-governance',
      scheduler_backend: 'r03_workflow_scheduler',
      cron_expression: '0 8 * * MON',
      timezone: 'UTC',
      require_fresh_sources_hours: 168,
      include_delta_since_last_run: true,
      citation_verification_gate: 'strict',
      delivery_targets: [
        {
          channel: 'email_digest',
          destination: 'exec-briefings@example.com',
          format: 'markdown_summary_with_citations',
        },
        {
          channel: 'r08_enterprise_chat',
          destination: '#weekly-research-briefings',
          format: 'card_with_source_links',
        },
      ],
      max_runtime_seconds: 300,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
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
      eval_suite_name: 'Q4 R16 Synthesis & Citation Matrix',
      evaluator_engine: 'r16_eval_harness',
      dataset_ref: 'eval://adv-notebook-golden-qa-v3',
      sample_count: 150,
      variants: [
        {
          variant_id: 'var-semantic-inline',
          prompt_version: 'synth-v4.2',
          chunking_strategy: 'semantic_512_overlap_64',
          citation_mode: 'inline_numbered_strict',
        },
        {
          variant_id: 'var-hierarchical-footnote',
          prompt_version: 'synth-v4.3-rc1',
          chunking_strategy: 'hierarchical_parent_child',
          citation_mode: 'claim_anchored_footnote',
        },
      ],
      metrics: [
        'citation_precision',
        'citation_recall',
        'groundedness_score',
        'p95_latency_ms',
        'cost_per_1k_queries_usd',
      ],
      regression_thresholds: {
        min_citation_precision: 0.92,
        min_groundedness_score: 0.9,
        max_p95_latency_ms: 4200,
      },
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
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
