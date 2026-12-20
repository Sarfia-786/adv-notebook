'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch16EngineId =
  | 'R41-F76'
  | 'R41-F77'
  | 'R41-F78'
  | 'R41-F79'
  | 'R41-F80'

const BATCH16_ENGINES: readonly EngineConfig<Batch16EngineId>[] = [
  {
    id: 'R41-F76',
    shortLabel: 'R41-F76 Gap Detector',
    name: 'Cross-Domain Hypothesis & Literature Gap Detector',
    description:
      'Analyzes multi-domain citation graphs and semantic clusters to surface under-explored intersections, contradictory claims, and testable cross-domain hypotheses with supporting literature gaps.',
    route:
      '/api/v2/adv_notebook/cross-domain-hypothesis-literature-gap-detector',
    defaultPayload: {
      analysis_name: 'Solid-State Electrolytes × ML Potentials Gap Scan',
      notebook_id: 'nb-materials-ai-2026',
      domains: [
        'solid_state_electrolytes',
        'equivariant_graph_neural_networks',
        'cryo_em_characterization',
      ],
      citation_horizon_years: 5,
      min_cross_domain_novelty_score: 0.72,
      include_contradiction_clusters: true,
      max_hypotheses: 8,
      evidence_sources: [
        {
          corpus_id: 'corp-arxiv-condmat',
          document_count: 14200,
          weight: 0.5,
        },
        {
          corpus_id: 'corp-openalex-materials',
          document_count: 28900,
          weight: 0.5,
        },
      ],
      require_falsifiable_experiment_plan: true,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
  {
    id: 'R41-F77',
    shortLabel: 'R41-F77 Offline Desktop',
    name: 'Native Offline Desktop Studio',
    description:
      'Configures the local-first desktop packaging, encrypted SQLite/vector store sync, offline model weights cache, and conflict-free delta reconciliation when connectivity resumes.',
    route: '/api/v2/adv_notebook/native-offline-desktop-studio',
    defaultPayload: {
      profile_name: 'Field Research Air-Gapped Desktop Profile',
      target_platforms: ['macos_arm64', 'windows_x64', 'linux_appimage'],
      local_storage_engine: 'sqlite_wal_vec',
      encrypt_local_vault: true,
      sync_strategy: 'crdt_delta_on_reconnect',
      offline_capabilities: [
        {
          capability: 'pdf_ocr_and_chunking',
          enabled: true,
          local_runtime: 'bundled_onnx',
        },
        {
          capability: 'local_hybrid_search',
          enabled: true,
          local_runtime: 'sqlite_fts5_vec',
        },
        {
          capability: 'offline_synthesis',
          enabled: true,
          local_runtime: 'llama_cpp_metal_cuda',
        },
      ],
      max_local_cache_gb: 24,
      background_update_channel: 'stable',
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
  {
    id: 'R41-F78',
    shortLabel: 'R41-F78 One-Click Migrator',
    name: 'Zotero, Readwise, Obsidian & NotebookLM One-Click Migrator',
    description:
      'Imports libraries, highlights, bidirectional wikilinks, tags, and source bundles from Zotero, Readwise, Obsidian vaults, and NotebookLM exports while preserving provenance and attachment references.',
    route:
      '/api/v2/adv_notebook/zotero-readwise-obsidian-notebooklm-one-click-migrator',
    defaultPayload: {
      migration_job_name: 'Research Workspace Consolidation Import',
      target_notebook_id: 'nb-unified-library',
      deduplicate_by_doi_and_hash: true,
      preserve_folder_hierarchy_as_tags: true,
      preserve_bidirectional_links: true,
      sources: [
        {
          provider: 'zotero',
          export_format: 'better_bibtex_json',
          collection_filter: 'PhD-Core-Reading',
          include_annotations: true,
        },
        {
          provider: 'readwise',
          export_format: 'api_v2_highlights',
          collection_filter: 'all_books_and_articles',
          include_annotations: true,
        },
        {
          provider: 'obsidian',
          export_format: 'markdown_vault_zip',
          collection_filter: 'Research/',
          include_annotations: true,
        },
        {
          provider: 'notebooklm',
          export_format: 'notebook_bundle_json',
          collection_filter: 'Q4-Synthesis-Pack',
          include_annotations: true,
        },
      ],
      dry_run_validation: true,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
  {
    id: 'R41-F79',
    shortLabel: 'R41-F79 Open-Weight Matrix',
    name: 'Open-Weight AI Model Research Matrix',
    description:
      'Benchmarks and routes across self-hosted open-weight models by context window, citation faithfulness, quantization footprint, throughput, license constraints, and task suitability.',
    route: '/api/v2/adv_notebook/open-weight-ai-model-research-matrix',
    defaultPayload: {
      matrix_name: 'Q4 Open-Weight Research & Citation Benchmark',
      hardware_profile: '2x_h100_80gb_sxm',
      evaluation_dataset: 'eval://adv-notebook-openweight-v2',
      candidate_models: [
        {
          model_id: 'llama-3.3-70b-instruct',
          quantization: 'fp8',
          context_window: 131072,
          license: 'llama3.3_community',
          target_task: 'long_context_synthesis',
        },
        {
          model_id: 'qwen-2.5-32b-instruct',
          quantization: 'awq_int4',
          context_window: 65536,
          license: 'apache-2.0',
          target_task: 'structured_citation_extraction',
        },
        {
          model_id: 'deepseek-r1-distill-qwen-32b',
          quantization: 'bf16',
          context_window: 65536,
          license: 'mit',
          target_task: 'cross_domain_hypothesis_reasoning',
        },
      ],
      selection_weights: {
        citation_faithfulness: 0.4,
        reasoning_accuracy: 0.25,
        tokens_per_second: 0.2,
        vram_efficiency: 0.15,
      },
      enforce_permissive_license_only: false,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
  {
    id: 'R41-F80',
    shortLabel: 'R41-F80 Launch Gate',
    name: 'Final Launch Readiness Verification Gate',
    description:
      'Executes the end-to-end production release checklist spanning security posture, provenance integrity, SLO load tests, migration parity, rollback drills, and sign-off approvals before GA cutover.',
    route: '/api/v2/adv_notebook/final-launch-readiness-verification-gate',
    defaultPayload: {
      release_tag: 'r41-ga-v1.0.0',
      environment: 'prod-us-west-2',
      gate_mode: 'strict_blocking',
      checks: [
        {
          check_id: 'sec-rbac-and-audit-ledger',
          category: 'security_compliance',
          required_pass: true,
          threshold: 'zero_critical_or_high_findings',
        },
        {
          check_id: 'perf-p95-rag-slo',
          category: 'reliability_slo',
          required_pass: true,
          threshold: 'p95_latency_ms <= 4000 && error_rate < 0.005',
        },
        {
          check_id: 'data-parity-and-rollback-drill',
          category: 'storage_resilience',
          required_pass: true,
          threshold: 'row_and_vector_parity == 1.0 && rto_minutes <= 15',
        },
        {
          check_id: 'eval-citation-groundedness',
          category: 'quality_evals',
          required_pass: true,
          threshold: 'citation_precision >= 0.92 && groundedness >= 0.90',
        },
      ],
      required_approvers: [
        'eng-lead@strataiq.internal',
        'security-oncall@strataiq.internal',
        'release-manager@strataiq.internal',
      ],
      allow_waiver_overrides: false,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
] as const

export function Batch16StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={16}
      title="Batch 16 · Gap Detection, Offline Desktop, Migrator, Open-Weight Matrix & Launch Gate (R41-F76 – R41-F80)"
      subtitle="Cross-domain hypothesis and literature gap detector, native offline desktop studio, Zotero/Readwise/Obsidian/NotebookLM one-click migrator, open-weight AI model research matrix, and final launch readiness verification gate."
      engines={BATCH16_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
