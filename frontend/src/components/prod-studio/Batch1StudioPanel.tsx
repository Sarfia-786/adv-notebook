'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type EngineId = 'R41-F01' | 'R41-F02' | 'R41-F03' | 'R41-F04' | 'R41-F05'

const BATCH1_ENGINES: readonly EngineConfig<EngineId>[] = [
  {
    id: 'R41-F01',
    shortLabel: 'R41-F01 Graph RAG',
    name: 'Graph RAG Cross-Notebook Engine',
    description:
      'Multi-hop entity & community graph synthesis across linked notebooks.',
    route: '/api/v2/adv_notebook/r42-graph-rag-cross-notebook-engine',
    defaultPayload: {
      title: 'Cross-Notebook Architecture Synthesis',
      query: 'Identify shared architectural bottlenecks across active research notebooks',
      notebook_ids: ['nb_core_research', 'nb_prod_architecture'],
      max_hops: 2,
      top_k: 12,
      include_community_summaries: true,
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
    },
  },
  {
    id: 'R41-F02',
    shortLabel: 'R41-F02 Podcasts',
    name: '646-Lang Multi-Speaker Podcasts',
    description:
      'Multilingual multi-speaker podcast synthesis supporting up to 646 languages.',
    route: '/api/v2/adv_notebook/r02-646-lang-multi-speaker-podcasts',
    defaultPayload: {
      title: 'Weekly Research Briefing Episode',
      source_notebook_id: 'nb_core_research',
      language_code: 'en-US',
      target_duration_minutes: 8,
      speakers: [
        { role: 'host', name: 'Alex', voice_profile: 'warm_editorial' },
        { role: 'analyst', name: 'Maya', voice_profile: 'crisp_technical' },
      ],
      script_style: 'conversational_deep_dive',
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
    },
  },
  {
    id: 'R41-F03',
    shortLabel: 'R41-F03 Live Voice Q&A',
    name: 'Interactive Podcast Live Voice Q&A',
    description:
      'Low-latency barge-in voice Q&A session anchored to podcast transcripts.',
    route: '/api/v2/adv_notebook/interactive-podcast-live-voice-q-a',
    defaultPayload: {
      title: 'Live Listener Q&A Session',
      episode_id: 'ep_weekly_briefing_01',
      question_text: 'How does the graph index handle incremental document updates?',
      barge_in_enabled: true,
      voice_locale: 'en-US',
      max_response_seconds: 30,
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
    },
  },
  {
    id: 'R41-F04',
    shortLabel: 'R41-F04 PDF Citations',
    name: 'Clickable R01 PDF Bounding Citations',
    description:
      'Coordinate-accurate PDF bounding-box citation extraction and verification.',
    route: '/api/v2/adv_notebook/clickable-r01-pdf-bounding-citations',
    defaultPayload: {
      title: 'Quarterly Report Citation Extraction',
      document_id: 'doc_r01_quarterly_report',
      page_range: { start: 1, end: 12 },
      extract_bounding_boxes: true,
      coordinate_space: 'normalized_0_1',
      min_confidence: 0.85,
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
    },
  },
  {
    id: 'R41-F05',
    shortLabel: 'R41-F05 Local Audio',
    name: 'R10 Local Audio/Meeting Ingestion',
    description:
      'Local-first meeting audio diarization, transcription, and action-item indexing.',
    route: '/api/v2/adv_notebook/r10-local-audio-meeting-ingestion',
    defaultPayload: {
      title: 'Engineering Sync Recording Ingestion',
      source_uri: 'local://meetings/eng-sync-2026-12.wav',
      diarization_enabled: true,
      language_hint: 'auto',
      extract_action_items: true,
      sample_rate_hz: 16000,
    },
    defaultUpdatePatch: {
      status: 'completed',
      metadata: { reviewed_by_ui: true },
    },
  },
] as const

export function Batch1StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={1}
      title="Batch 1 · Core Intelligence & Audio Engines (R41-F01 – R41-F05)"
      subtitle="Graph RAG synthesis, 646-language podcasts, live voice Q&A, PDF bounding-box citations, and local audio ingestion."
      engines={BATCH1_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
