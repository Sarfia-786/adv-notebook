'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch12EngineId =
  | 'R41-F56'
  | 'R41-F57'
  | 'R41-F58'
  | 'R41-F59'
  | 'R41-F60'

const BATCH12_ENGINES: readonly EngineConfig<Batch12EngineId>[] = [
  {
    id: 'R41-F56',
    shortLabel: 'R41-F56 Browser Clipper',
    name: 'One-Click Browser Clipper & Deep Web Research Harvester',
    description:
      'SSRF-safe web capture, boilerplate stripping, canonical URL deduplication, and multi-source deep-research harvest queues.',
    route:
      '/api/v2/adv_notebook/one-click-browser-clipper-deep-web-research-harvester',
    defaultPayload: {
      harvest_title: '2026 Enterprise RAG Latency Benchmarks',
      capture_mode: 'deep_research_harvester',
      deduplicate_canonical_urls: true,
      strip_boilerplate: true,
      max_hops: 2,
      seed_urls: [
        'https://arxiv.org/abs/2612.00142',
        'https://engineering.example.com/hybrid-graph-vector-search',
      ],
      clips: [
        {
          clip_id: 'clip-001',
          url: 'https://arxiv.org/abs/2612.00142',
          title: 'Hybrid Graph-Vector Retrieval at 10M Scale',
          selected_text:
            'Combining HNSW vector search with BM25 lexical scoring reduces p95 recall misses by 31%.',
          tags: ['rag', 'latency', 'benchmarks'],
        },
        {
          clip_id: 'clip-002',
          url: 'https://engineering.example.com/hybrid-graph-vector-search',
          title: 'Production Reranking Cost Controls',
          selected_text:
            'Quantized cross-encoders cut GPU inference cost by 48% with <0.4% NDCG@10 drop.',
          tags: ['reranking', 'cost'],
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
  {
    id: 'R41-F57',
    shortLabel: 'R41-F57 Diff Alerts',
    name: 'Source-Change Diff Alerts & Automated Brief Re-Synthesis',
    description:
      'Monitors tracked sources for structural and semantic diffs, generates severity-ranked alerts, and triggers delta brief re-synthesis.',
    route:
      '/api/v2/adv_notebook/source-change-diff-alerts-automated-brief-resynthesis',
    defaultPayload: {
      watch_name: 'Acme 10-K Risk Factor Monitor',
      source_id: 'sec-10k-acme-2026',
      previous_snapshot_hash: 'sha256:9f2c1b4a08e7d3c2',
      current_snapshot_hash: 'sha256:4a8d9e1f6b3c02a5',
      diff_threshold_pct: 5.0,
      auto_resynthesize_brief: true,
      notify_channels: ['in_app', 'digest_email'],
      changed_sections: [
        {
          section_id: 'item-1a-cyber',
          heading: 'Item 1A: Cybersecurity & AI Governance Risk',
          previous_excerpt:
            'No material vendor concentration incidents were reported in FY2025.',
          current_excerpt:
            'Updated vendor concentration disclosure covering two EU AI Act compliance audits in Q4 FY2026.',
          change_type: 'modified',
          severity: 'high',
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
  {
    id: 'R41-F58',
    shortLabel: 'R41-F58 Mind Map Canvas',
    name: 'Interactive Mind Map & Causal Concept Canvas',
    description:
      'Transforms grounded notebook clusters into directed causal concept graphs with cited edges, layout coordinates, and contradiction flags.',
    route: '/api/v2/adv_notebook/interactive-mind-map-causal-concept-canvas',
    defaultPayload: {
      canvas_title: 'Q4 Gross Margin Drivers & Risks',
      layout_mode: 'hierarchical_causal',
      include_contradictions: true,
      nodes: [
        {
          node_id: 'n-gpu-opt',
          label: 'Quantized Reranker Rollout',
          node_type: 'driver',
          source_citations: [{ source_id: 'eng-q4-report', page: 5 }],
        },
        {
          node_id: 'n-margin',
          label: 'Gross Margin (+210 bps YoY)',
          node_type: 'outcome',
          source_citations: [{ source_id: 'sec-10k-2026', page: 14 }],
        },
        {
          node_id: 'n-eu-audit',
          label: 'EU AI Act Compliance Cost',
          node_type: 'risk',
          source_citations: [{ source_id: 'sec-10k-2026', page: 29 }],
        },
      ],
      edges: [
        {
          source_node_id: 'n-gpu-opt',
          target_node_id: 'n-margin',
          relation: 'increases',
          confidence: 0.92,
        },
        {
          source_node_id: 'n-eu-audit',
          target_node_id: 'n-margin',
          relation: 'pressures',
          confidence: 0.81,
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
  {
    id: 'R41-F59',
    shortLabel: 'R41-F59 Extraction Tables',
    name: 'Structured Extraction Tables (Lit Review & Due Diligence)',
    description:
      'Extracts schema-enforced comparison matrices across PDFs and filings with cell-level citations, confidence scores, and CSV/JSON export.',
    route:
      '/api/v2/adv_notebook/structured-extraction-tables-lit-review-due-diligence',
    defaultPayload: {
      table_title: 'Vendor Security & Compliance Due Diligence Matrix',
      preset_mode: 'due_diligence',
      export_format: 'json',
      require_cell_citations: true,
      columns: [
        { key: 'vendor', label: 'Vendor', data_type: 'string' },
        { key: 'soc2_type2', label: 'SOC 2 Type II', data_type: 'boolean' },
        { key: 'data_residency', label: 'Data Residency', data_type: 'string' },
        {
          key: 'annual_contract_usd',
          label: 'ACV (USD)',
          data_type: 'number',
        },
      ],
      source_ids: ['rfp-vendor-a', 'rfp-vendor-b'],
      rows: [
        {
          row_id: 'row-1',
          values: {
            vendor: 'StrataIQ Cloud',
            soc2_type2: true,
            data_residency: 'US / EU / India',
            annual_contract_usd: 48000,
          },
          cell_citations: {
            soc2_type2: { source_id: 'rfp-vendor-a', page: 7 },
            annual_contract_usd: { source_id: 'rfp-vendor-a', page: 12 },
          },
        },
        {
          row_id: 'row-2',
          values: {
            vendor: 'VaultSearch Enterprise',
            soc2_type2: true,
            data_residency: 'US only',
            annual_contract_usd: 62000,
          },
          cell_citations: {
            soc2_type2: { source_id: 'rfp-vendor-b', page: 4 },
            annual_contract_usd: { source_id: 'rfp-vendor-b', page: 9 },
          },
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
  {
    id: 'R41-F60',
    shortLabel: 'R41-F60 Flashcards & Tutor',
    name: 'Spaced-Repetition Flashcards & R42 DeepTutor Escalation',
    description:
      'Generates citation-backed SM-2 spaced-repetition decks from notebook insights and escalates repeated misses to R42 DeepTutor sessions.',
    route:
      '/api/v2/adv_notebook/spaced-repetition-flashcards-r42-deeptutor-escalation',
    defaultPayload: {
      deck_title: 'RAG Architecture & Evaluation Mastery',
      scheduler: 'sm2',
      escalation_miss_threshold: 2,
      deeptutor_handoff_enabled: true,
      learner_id: 'analyst-042',
      cards: [
        {
          card_id: 'fc-001',
          front:
            'Why pair HNSW dense retrieval with BM25 sparse scoring in enterprise search?',
          back: 'BM25 preserves exact-match recall for identifiers, codes, and rare terms while HNSW captures semantic similarity.',
          ease_factor: 2.5,
          interval_days: 1,
          lapse_count: 2,
          source_citations: [{ source_id: 'arxiv-2612-00142', page: 3 }],
        },
        {
          card_id: 'fc-002',
          front:
            'What tradeoff does quantized cross-encoder reranking optimize?',
          back: 'It cuts GPU inference cost by roughly 48% with less than 0.4% drop in NDCG@10.',
          ease_factor: 2.5,
          interval_days: 3,
          lapse_count: 0,
          source_citations: [{ source_id: 'eng-rerank-blog', page: 2 }],
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
] as const

export function Batch12StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={12}
      title="Batch 12 · Harvesting, Diffs, Canvases, Tables & Mastery (R41-F56 – R41-F60)"
      subtitle="One-click browser clipper and web harvester, source-change diff alerts, interactive causal mind maps, structured extraction tables, and spaced-repetition flashcards with R42 DeepTutor escalation."
      engines={BATCH12_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
