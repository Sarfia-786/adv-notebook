'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type EngineId = 'R41-F01' | 'R41-F02' | 'R41-F03' | 'R41-F04' | 'R41-F05'

export const BATCH1_ENGINES: readonly EngineConfig<EngineId>[] = [
  {
    id: 'R41-F01',
    shortLabel: 'R41-F01 Graph RAG',
    name: 'Graph RAG Cross-Notebook Engine',
    description:
      'Multi-hop entity & community graph synthesis across linked notebooks.',
    route: '/api/v2/adv_notebook/r42-graph-rag-cross-notebook-engine',
    defaultPayload: {
      query: 'What evidence supports the main finding?',
      notebook_ids: [
        'literature'
      ],
      max_hops: 2,
      top_k: 12
    },
    defaultUpdatePatch: {
      status_override: 'archived'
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
      episode_title: 'Weekly review',
      source_ids: [
        'review'
      ],
      target_language: 'en-US',
      speakers: [
        {
          speaker_id: 'host',
          voice_name: 'alloy',
          bcp47_lang: 'en-US'
        },
        {
          speaker_id: 'guest',
          voice_name: 'nova',
          bcp47_lang: 'en-US'
        }
      ]
    },
    defaultUpdatePatch: {
      status_override: 'archived'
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
      podcast_episode_id: 'briefing'
    },
    defaultUpdatePatch: {
      delta_turns: [
        {
          actor_id: 'host',
          lamport_ts: 1,
          utterance: 'What were the main findings?'
        }
      ]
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
      source_id: 'report',
      document_sha256: '92e8774ad18ad669652442f11e9fc8b3d2d1565ae6ef34dffbac14125108bf90',
      spans: [
        {
          page: 1,
          x0: 0.1,
          y0: 0.2,
          x1: 0.6,
          y1: 0.25,
          quote: 'Research brief'
        }
      ]
    },
    defaultUpdatePatch: {
      min_confidence: 0.9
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
      meeting_title: 'Research meeting',
      duration_seconds: 180,
      audio_sha256: '92e8774ad18ad669652442f11e9fc8b3d2d1565ae6ef34dffbac14125108bf90'
    },
    defaultUpdatePatch: {
      policy_dag: [
        {
          rule_id: 'review',
          action: 'allow',
          condition_expr: 'consent'
        }
      ]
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
