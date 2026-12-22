'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch9EngineId =
  | 'R41-F41'
  | 'R41-F42'
  | 'R41-F43'
  | 'R41-F44'
  | 'R41-F45'

export const BATCH9_ENGINES: readonly EngineConfig<Batch9EngineId>[] = [
  {
    id: 'R41-F41',
    shortLabel: 'R41-F41 Multi-Thousand Scale',
    name: 'Unlimited-Scale Multi-Thousand-Source Notebook Engine',
    description:
      'Multi-thousand-source notebook sharding, corpus size accounting, and R24/R42 hybrid retrieval routing.',
    route: '/api/v2/adv_notebook/unlimited-scale-multi-thousand-source-notebook-engine',
    defaultPayload: {
      notebook_id: 'nb-macro-10k',
      source_count: 12500,
      total_corpus_mb: 8400.0,
      routing_mode: 'r24_r42_hybrid',
      shard_count: 8,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'indexed',
    },
  },
  {
    id: 'R41-F42',
    shortLabel: 'R41-F42 Streaming Splitter OCR',
    name: 'Large-File Streaming Splitter & R34 OCR Bridge',
    description:
      'Streaming chunked splitting for multi-gigabyte PDF bundles with R34 OCR bridging and automatic temp file purging.',
    route: '/api/v2/adv_notebook/large-file-streaming-splitter-r34-ocr-bridge',
    defaultPayload: {
      filename: 'discovery-bundle-2.4gb.pdf',
      file_size_mb: 2450.0,
      total_pages: 4800,
      chunk_pages: 60,
      auto_purge_temp: true,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'ocr_completed',
    },
  },
  {
    id: 'R41-F43',
    shortLabel: 'R41-F43 DuckDB Querying',
    name: 'Full-Precision Spreadsheet & DuckDB Quantitative Querying',
    description:
      'Zero-truncation DuckDB SQL execution over million-row Parquet and spreadsheet datasets with full numeric precision.',
    route: '/api/v2/adv_notebook/full-precision-spreadsheet-duckdb-quantitative-querying',
    defaultPayload: {
      dataset_name: 'q4_financials_1m_rows.parquet',
      sql_query:
        'SELECT region, SUM(revenue) AS total_rev FROM financials GROUP BY region',
      row_count: 1000000,
      column_count: 32,
      truncated_rows: 0,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'cached',
    },
  },
  {
    id: 'R41-F44',
    shortLabel: 'R41-F44 Federated Synthesis',
    name: 'Cross-Notebook Federated Synthesis Meta-Workspaces',
    description:
      'ACL-scoped federated synthesis queries spanning multiple notebooks inside a shared meta-workspace.',
    route: '/api/v2/adv_notebook/cross-notebook-federated-synthesis-meta-workspaces',
    defaultPayload: {
      workspace_name: 'EMEA Diligence Meta-Workspace',
      notebook_ids: ['nb-legal-01', 'nb-fin-02', 'nb-tech-03'],
      actor_acl_scopes: ['read:legal', 'read:fin', 'read:tech'],
      required_acl_scopes: ['read:legal', 'read:fin'],
      synthesis_query: 'Identify margin risks across Q4 filings',
      query_latency_ms: 640.0,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'synthesized',
    },
  },
  {
    id: 'R41-F45',
    shortLabel: 'R41-F45 Visual Citation BBox',
    name: 'Visual Bounding-Box PDF & Slide Citation Grounding',
    description:
      'Normalized page bounding-box anchors, deskew compensation, and jump-accuracy telemetry for grounded citations.',
    route: '/api/v2/adv_notebook/visual-bounding-box-pdf-slide-citation-grounding',
    defaultPayload: {
      source_id: 'src-10k-2026',
      claim_text: 'Gross margin expanded 210 bps YoY.',
      anchors: [
        {
          chunk_uuid: 'chk-8812-a',
          page_number: 14,
          x0: 0.12,
          y0: 0.34,
          x1: 0.88,
          y1: 0.42,
          deskew_deg: 0.5,
        },
      ],
      jump_accuracy_pct: 98.4,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'grounded',
    },
  },
] as const

export function Batch9StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={9}
      title="Batch 9 · Hyper-Scale, DuckDB & Visual Grounding (R41-F41 – R41-F45)"
      subtitle="Multi-thousand-source notebooks, streaming PDF splitter, DuckDB SQL, federated synthesis, and visual bbox grounding."
      engines={BATCH9_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
