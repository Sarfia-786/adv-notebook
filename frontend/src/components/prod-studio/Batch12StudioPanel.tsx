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

export const BATCH12_ENGINES: readonly EngineConfig<Batch12EngineId>[] = [
  {
    id: 'R41-F56',
    shortLabel: 'R41-F56 Browser Clipper',
    name: 'One-Click Browser Clipper & Deep Web Research Harvester',
    description:
      'SSRF-safe web capture, boilerplate stripping, canonical URL deduplication, and multi-source deep-research harvest queues.',
    route:
      '/api/v2/adv_notebook/one-click-browser-clipper-deep-web-research-harvester',
    defaultPayload: {
      source_url: 'https://www.w3.org/TR/WCAG22/',
      page_title: 'Accessibility guidelines'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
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
      source_id: 'guidelines',
      brief_id: 'review',
      baseline_text: 'Test the keyboard flow.',
      updated_text: 'Test keyboard and screen reader flows.'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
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
      title: 'Research questions'
    },
    defaultUpdatePatch: {
      title: 'Updated research questions'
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
      title: 'Study outcomes'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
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
      deck_title: 'Study techniques',
      desired_retention: 0.9,
      card_count: 10
    },
    defaultUpdatePatch: {
      status_override: 'paused'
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
