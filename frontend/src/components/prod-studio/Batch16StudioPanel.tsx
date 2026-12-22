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

export const BATCH16_ENGINES: readonly EngineConfig<Batch16EngineId>[] = [
  {
    id: 'R41-F76',
    shortLabel: 'R41-F76 Gap Detector',
    name: 'Cross-Domain Hypothesis & Literature Gap Detector',
    description:
      'Analyzes multi-domain citation graphs and semantic clusters to surface under-explored intersections, contradictory claims, and testable cross-domain hypotheses with supporting literature gaps.',
    route:
      '/api/v2/adv_notebook/cross-domain-hypothesis-literature-gap-detector',
    defaultPayload: {
      corpus_name: 'Review',
      edges: [
        {
          source_concept: 'Memory',
          target_concept: 'Learning',
          domain: 'education',
          citation_id: 'review'
        }
      ]
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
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
      vault_name: 'Field notes'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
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
      title: 'Literature library'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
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
      profile_name: 'Offline CPU',
      candidate_models: [
        'Mistral 7B'
      ]
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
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
      release_version: '1.0.0',
      completed_feature_count: 0
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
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
