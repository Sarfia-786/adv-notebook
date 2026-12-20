'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch10EngineId =
  | 'R41-F46'
  | 'R41-F47'
  | 'R41-F48'
  | 'R41-F49'
  | 'R41-F50'

export const BATCH10_ENGINES: readonly EngineConfig<Batch10EngineId>[] = [
  {
    id: 'R41-F46',
    shortLabel: 'R41-F46 Media Timestamps',
    name: 'Video & Audio Source Timestamp Citations',
    description:
      'Sub-second audio/video quote alignment, seek-latency telemetry, and jumpable media timestamp citations.',
    route: '/api/v2/adv_notebook/video-audio-source-timestamp-citations',
    defaultPayload: {
      media_id: 'vod-earnings-q4',
      media_duration_ms: 3600000,
      quote_text: 'Cloud margin hit 74 percent in Q4.',
      start_ms: 412000,
      end_ms: 421500,
      seek_latency_ms: 145.0,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'verified',
    },
  },
  {
    id: 'R41-F47',
    shortLabel: 'R41-F47 Contradiction Matrix',
    name: 'Automated Contradiction, Consensus & Bias Matrix',
    description:
      'Cross-source claim clustering that surfaces supporting vs. contradicting stances, cohort skew, and conflict recall metrics.',
    route: '/api/v2/adv_notebook/automated-contradiction-consensus-bias-matrix',
    defaultPayload: {
      topic: '2027 AI Capex Forecast',
      claims: [
        {
          claim_id: 'c1',
          source_id: 'doc-a',
          stance: 'supports',
          cohort: 'hyperscalers',
          summary: 'Capex grows 28% YoY',
        },
        {
          claim_id: 'c2',
          source_id: 'doc-b',
          stance: 'contradicts',
          cohort: 'hyperscalers',
          summary: 'Capex flattens after Q2',
        },
      ],
      conflict_recall_pct: 91.5,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'reviewed',
    },
  },
  {
    id: 'R41-F48',
    shortLabel: 'R41-F48 Zero-Parametric Audit',
    name: 'Strict Source-Only Zero-Parametric Audit Mode',
    description:
      'Sentence-level source-chunk grounding lock with explicit abstention enforcement when sources omit requested facts.',
    route: '/api/v2/adv_notebook/strict-source-only-zero-parametric-audit-mode',
    defaultPayload: {
      brief_id: 'brief-clinical-09',
      strict_lock: true,
      sentences: [
        {
          sentence_id: 's1',
          text: 'Cohort A achieved 94% response rate.',
          source_chunk_ids: ['chk-101'],
          abstained: false,
        },
        {
          sentence_id: 's2',
          text: 'Long-term 5-year survival was not reported in the provided sources.',
          source_chunk_ids: [],
          abstained: true,
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'verified',
    },
  },
  {
    id: 'R41-F49',
    shortLabel: 'R41-F49 Audio Studio',
    name: 'Script-Editable Multi-Speaker Audio Overview Studio',
    description:
      'Editable multi-speaker dialogue turns, emotion cues, custom pronunciation glossaries, and TTS render duration estimates.',
    route: '/api/v2/adv_notebook/script-editable-multi-speaker-audio-overview-studio',
    defaultPayload: {
      episode_title: 'Q4 StrataIQ Research Deep Dive',
      tts_engine: 'kokoro_82m_cpu',
      turns: [
        {
          speaker: 'Host_A',
          line: 'Welcome back to the Q4 synthesis briefing.',
          emotion: 'curious',
        },
        {
          speaker: 'Host_B',
          line: 'The standout number is 210 bps gross margin expansion.',
          emotion: 'emphatic',
        },
      ],
      pronunciation_glossary: {
        StrataIQ: 'STRAH-tah-eye-kyoo',
      },
      estimated_render_sec: 11.5,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'rendered',
    },
  },
  {
    id: 'R41-F50',
    shortLabel: 'R41-F50 Live Interruption',
    name: 'Interactive Live-Interruption Podcast Mode',
    description:
      'Full-duplex barge-in listener Q&A with acoustic echo cancellation, ephemeral voice-buffer privacy, and seamless playback resume.',
    route: '/api/v2/adv_notebook/interactive-live-interruption-podcast-mode',
    defaultPayload: {
      episode_id: 'ep-q4-01',
      pause_offset_ms: 184000,
      listener_question: 'Which filing cited the 210 bps margin expansion?',
      aec_enabled: true,
      persist_voice_buffer: false,
      barge_in_reply_ms: 420.0,
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'resumed',
    },
  },
] as const

export function Batch10StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={10}
      title="Batch 10 · Media Grounding, Audits & Audio Studio (R41-F46 – R41-F50)"
      subtitle="Media timestamp citations, contradiction matrix, zero-parametric audit mode, script-editable audio studio, and live interruption."
      engines={BATCH10_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
