'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch11EngineId =
  | 'R41-F51'
  | 'R41-F52'
  | 'R41-F53'
  | 'R41-F54'
  | 'R41-F55'

export const BATCH11_ENGINES: readonly EngineConfig<Batch11EngineId>[] = [
  {
    id: 'R41-F51',
    shortLabel: 'R41-F51 Multilingual Dubs',
    name: 'Multilingual 646-Language Dubbed Audio Briefs (R02)',
    description:
      'BCP-47 multi-dialect audio dubbing with R22 voice-clone consent receipts, pinned-glossary SSML transcreation, and content-hash deduplication.',
    route: '/api/v2/adv_notebook/multilingual-646-language-dubbed-audio-briefs',
    defaultPayload: {
      brief_title: 'Q4 Global Revenue & AI Margin Brief',
      source_language: 'en-US',
      target_languages: ['es-MX', 'hi-IN', 'ja-JP'],
      tts_engine: 'kokoro_82m_cpu',
      voice_profile: 'exec-brief-warm',
      voice_clone_requested: true,
      voice_consent_token: 'r22-consent-verified-2026',
      consent_subject_id: 'speaker-ceo-01',
      pinned_glossary: {
        StrataIQ: 'StrataIQ',
        EBITDA: 'EBITDA',
      },
      source_script_segments: [
        {
          segment_id: 'seg-1',
          speaker: 'Host_A',
          text: 'StrataIQ expanded EBITDA margin by 210 basis points in Q4.',
        },
        {
          segment_id: 'seg-2',
          speaker: 'Host_B',
          text: 'Enterprise renewals drove 94 percent net retention across EMEA.',
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'published',
    },
  },
  {
    id: 'R41-F52',
    shortLabel: 'R41-F52 Slide Briefing Deck',
    name: 'Cited Audio-to-Visual Slide Briefing Deck (R30 + R01)',
    description:
      'Audio-synced slide decks with 40-word density condensation, mandatory inline source citations, and deterministic PDF/HTML export.',
    route: '/api/v2/adv_notebook/cited-audio-to-visual-slide-briefing-deck',
    defaultPayload: {
      deck_title: 'Q4 StrataIQ Executive Briefing Deck',
      audio_episode_id: 'ep-q4-2026',
      export_format: 'pdf',
      max_words_per_slide: 40,
      strict_word_cap: false,
      auto_condense: true,
      slides: [
        {
          slide_index: 1,
          headline: 'Q4 Margin Expansion Highlights',
          bullets: [
            'Gross margin rose 210 bps YoY to 74.2%.',
            'Enterprise ARR surpassed $18.4M across 140 teams.',
          ],
          audio_start_ms: 0,
          audio_end_ms: 45000,
          source_citations: [
            {
              source_id: 'sec-10k-2026',
              chunk_id: 'chk-042',
              page: 14,
            },
          ],
        },
        {
          slide_index: 2,
          headline: '2027 Sovereign Cloud Roadmap',
          bullets: [
            'Air-gapped SurrealDB and Postgres parity ships in Q2.',
            'Zero-parametric citation verification active for legal accounts.',
          ],
          audio_start_ms: 45000,
          audio_end_ms: 92000,
          source_citations: [
            {
              source_id: 'roadmap-q1',
              chunk_id: 'chk-108',
              page: 3,
            },
          ],
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'published',
    },
  },
  {
    id: 'R41-F53',
    shortLabel: 'R41-F53 Podcast RSS Feed',
    name: 'Chaptered Podcast RSS Feed & Private Exec Briefing Push',
    description:
      'Revokable per-user HMAC RSS 2.0 feeds with Apple iTunes metadata, Podlove chapter markers, and SSRF-validated audio enclosures.',
    route:
      '/api/v2/adv_notebook/chaptered-podcast-rss-feed-private-exec-briefing-push',
    defaultPayload: {
      feed_title: 'Morning StrataIQ Executive Briefings',
      subscriber_id: 'exec-cfo-01',
      delivery_channel: 'apple_podcasts',
      token_ttl_days: 30,
      episodes: [
        {
          episode_id: 'ep-2026-12-19',
          title: 'Weekly Competitive Intelligence & Filings Digest',
          summary: 'Synthesized 18 earnings calls and 6 regulatory filings.',
          enclosure_url: 'https://cdn.example.com/briefings/ep-2026-12-19.mp3',
          enclosure_bytes: 4820192,
          duration_ms: 480000,
          chapters: [
            {
              title: 'Executive Summary',
              start_ms: 0,
              citation_url: 'https://example.com/briefs/summary',
            },
            {
              title: 'Margin & Capex Contradictions',
              start_ms: 145000,
              citation_url: 'https://example.com/briefs/capex',
            },
          ],
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      weekly_listen_rate_pct: 78.5,
      status_override: 'active',
    },
  },
  {
    id: 'R41-F54',
    shortLabel: 'R41-F54 Live Connectors',
    name: 'Live Auto-Syncing Source Connectors (Drive/Notion/Git/arXiv)',
    description:
      'SSRF-hardened live source sync connectors with ETag 304 conditional skipping and incremental SHA-256 content-hash diffing.',
    route: '/api/v2/adv_notebook/live-auto-syncing-source-connectors',
    defaultPayload: {
      connector_name: 'arXiv ML Systems Watch',
      connector_type: 'arxiv',
      source_url: 'https://export.arxiv.org/api/query?search_query=cat:cs.IR',
      sync_interval_minutes: 30,
      cron_expression: '*/30 * * * *',
      items: [
        {
          external_id: 'arxiv:2612.00142',
          title: 'Hybrid Graph-Vector Retrieval at 10M Scale',
          content_preview: 'Evaluates HNSW + BM25 + LightRAG multi-hop recall.',
          etag: '"v1-2612-00142"',
        },
        {
          external_id: 'arxiv:2612.00199',
          title: 'Token-Level Hallucination Verification for Legal RAG',
          content_preview: 'Benchmarks ModernBERT span entailment accuracy.',
          etag: '"v1-2612-00199"',
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      sync_interval_minutes: 15,
    },
  },
  {
    id: 'R41-F55',
    shortLabel: 'R41-F55 Meeting & Ticket Ingest',
    name: 'R10 Meeting-Series & R21 Ticket-Cluster Auto-Ingest',
    description:
      'Safe-Harbor PII/PHI scrubbing, topic-filter noise gating, and automatic theme cluster rollups across meetings and support tickets.',
    route:
      '/api/v2/adv_notebook/r10-meeting-series-r21-ticket-cluster-auto-ingest',
    defaultPayload: {
      pipeline_name: 'Q4 Customer Discovery & Escalations',
      pii_scrub_enabled: true,
      topic_filter: {
        include_topics: ['citation', 'sso', 'export'],
        exclude_topics: ['spam'],
        min_word_count: 3,
      },
      items: [
        {
          item_id: 'mtg-101',
          source_kind: 'r10_meeting',
          title: 'Enterprise Legal Discovery Sync',
          body_text:
            'Customer requested clickable PDF citation export and SAML SSO; contact legal@acme.example or 555-234-5678.',
          tags: ['citation', 'sso'],
          speaker_or_customer: 'alice@acme.example',
        },
        {
          item_id: 'tkt-204',
          source_kind: 'r21_ticket',
          title: 'PDF Export Citation Anchor Request',
          body_text:
            'Analyst team needs deterministic PDF export preserving inline chunk citation links.',
          tags: ['citation', 'export'],
          speaker_or_customer: 'Ops Team',
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'active',
    },
  },
] as const

export function Batch11StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={11}
      title="Batch 11 · Global Dubbing, Decks, RSS & Live Ingest (R41-F51 – R41-F55)"
      subtitle="646-language dubbed briefs, cited audio-to-slide decks, revokable private podcast RSS feeds, live auto-syncing connectors, and PII-scrubbed meeting/ticket ingest."
      engines={BATCH11_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
