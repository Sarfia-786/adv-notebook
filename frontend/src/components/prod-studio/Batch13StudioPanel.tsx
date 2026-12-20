'use client'

import { ProdStudioEnginePanel } from '@/components/prod-studio/ProdStudioEnginePanel'
import type {
  EngineConfig,
  ProdStudioBatchPanelProps,
} from '@/components/prod-studio/prodStudioShared'

export type Batch13EngineId =
  | 'R41-F61'
  | 'R41-F62'
  | 'R41-F63'
  | 'R41-F64'
  | 'R41-F65'

const BATCH13_ENGINES: readonly EngineConfig<Batch13EngineId>[] = [
  {
    id: 'R41-F61',
    shortLabel: 'R41-F61 Publication Export',
    name: 'Publication-Grade R01 PDF, LaTeX, BibTeX & RIS Export',
    description:
      'Compiles citation-verified notebooks into R01-style print PDFs, LaTeX manuscripts, BibTeX bibliographies, and RIS reference bundles.',
    route:
      '/api/v2/adv_notebook/publication-grade-r01-pdf-latex-bibtex-ris-export',
    defaultPayload: {
      export_title: '2026 Enterprise Hybrid Retrieval Study',
      template_profile: 'r01_academic_print',
      output_formats: ['pdf', 'latex', 'bibtex', 'ris'],
      citation_style: 'apa7',
      include_appendix_tables: true,
      include_provenance_footnotes: true,
      sections: [
        {
          section_id: 'sec-abstract',
          heading: 'Abstract',
          body: 'We evaluate hybrid graph-vector retrieval with quantized cross-encoder reranking across 10M enterprise documents.',
          citation_keys: ['chen2026hybrid', 'strataiq2026bench'],
        },
      ],
      references: [
        {
          citation_key: 'chen2026hybrid',
          title: 'Hybrid Graph-Vector Retrieval at 10M Scale',
          authors: ['Chen, M.', 'Patel, R.'],
          year: 2026,
          venue: 'arXiv:2612.00142',
          doi: '10.48550/arXiv.2612.00142',
        },
        {
          citation_key: 'strataiq2026bench',
          title: 'Production Reranking Cost Controls',
          authors: ['StrataIQ Research'],
          year: 2026,
          venue: 'StrataIQ Technical Report',
          doi: '10.5555/strataiq.2026.019',
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
  {
    id: 'R41-F62',
    shortLabel: 'R41-F62 Briefing & Redline',
    name: 'Executive Briefing Memo & Redlined Policy Brief Builder',
    description:
      'Drafts executive briefing memos and tracks redlined policy-brief revisions with clause-level rationale, citations, and sign-off status.',
    route:
      '/api/v2/adv_notebook/executive-briefing-memo-redlined-policy-brief-builder',
    defaultPayload: {
      memo_title: 'EU AI Act Vendor Concentration Policy Brief',
      document_mode: 'redlined_policy_brief',
      audience: 'Executive Risk Committee',
      base_version: 'v1.2',
      target_version: 'v1.3',
      require_clause_citations: true,
      redlines: [
        {
          clause_id: 'clause-4-2',
          section: 'Section 4.2: Third-Party Model Auditing',
          original_text:
            'Critical AI vendors shall submit annual compliance attestations.',
          proposed_text:
            'Critical AI vendors shall submit semi-annual compliance attestations aligned with EU AI Act Annex VIII documentation requirements.',
          rationale:
            'Reflects Q4 FY2026 audit findings and updated vendor concentration disclosure in Item 1A.',
          change_type: 'modify',
          source_citations: [{ source_id: 'sec-10k-acme-2026', page: 29 }],
        },
      ],
      decision_requests: [
        'Approve updated semi-annual vendor audit cadence effective Q1 2027.',
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
  {
    id: 'R41-F63',
    shortLabel: 'R41-F63 CRDT Note Pins',
    name: 'R11 Multiplayer CRDT Research Notebook & Note Pins',
    description:
      'Synchronizes collaborative research notebooks via conflict-free replicated state with anchored note pins, presence cursors, and thread resolution.',
    route:
      '/api/v2/adv_notebook/r11-multiplayer-crdt-research-notebook-note-pins',
    defaultPayload: {
      notebook_id: 'nb-q4-rag-review',
      crdt_engine: 'r11_yjs_compatible',
      room_title: 'Q4 Retrieval Evaluation Working Doc',
      state_vector_clock: { 'peer-alice': 14, 'peer-rohan': 9 },
      participants: [
        { user_id: 'peer-alice', display_name: 'Alice Kim', role: 'editor' },
        { user_id: 'peer-rohan', display_name: 'Rohan Mehta', role: 'reviewer' },
      ],
      note_pins: [
        {
          pin_id: 'pin-001',
          anchor_block_id: 'blk-latency-table',
          author_id: 'peer-alice',
          content: 'Verify p95 recall drop against latest HNSW efSearch=128 run.',
          status: 'open',
          source_citations: [{ source_id: 'arxiv-2612-00142', page: 4 }],
        },
        {
          pin_id: 'pin-002',
          anchor_block_id: 'blk-cost-summary',
          author_id: 'peer-rohan',
          content: 'Quantized reranker cost savings confirmed for staging cluster.',
          status: 'resolved',
          source_citations: [{ source_id: 'eng-rerank-blog', page: 2 }],
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
  {
    id: 'R41-F64',
    shortLabel: 'R41-F64 ReBAC Permissions',
    name: 'Granular R22 ReBAC Source-Level Notebook Permissions',
    description:
      'Enforces relationship-based access control down to individual notebook sources, citations, and export scopes with auditable policy checks.',
    route:
      '/api/v2/adv_notebook/granular-r22-rebac-source-level-notebook-permissions',
    defaultPayload: {
      notebook_id: 'nb-q4-ma-diligence',
      policy_engine: 'r22_rebac',
      default_access: 'deny',
      audit_logging_enabled: true,
      grants: [
        {
          grant_id: 'gr-001',
          subject: 'team:deal-analysts',
          relation: 'viewer',
          resource: 'source:sec-10k-acme-2026',
          can_export: false,
          can_cite_in_external_brief: false,
        },
        {
          grant_id: 'gr-002',
          subject: 'user:legal-counsel@example.com',
          relation: 'owner',
          resource: 'source:rfp-vendor-a',
          can_export: true,
          can_cite_in_external_brief: true,
        },
      ],
      access_checks: [
        {
          subject: 'team:deal-analysts',
          action: 'read',
          resource: 'source:sec-10k-acme-2026',
        },
        {
          subject: 'team:deal-analysts',
          action: 'export',
          resource: 'source:sec-10k-acme-2026',
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
  {
    id: 'R41-F65',
    shortLabel: 'R41-F65 Research Microsites',
    name: 'Client-Facing Branded Read-Only Research Microsites',
    description:
      'Publishes curated, read-only research microsites with custom branding, verified citation drawers, watermarking, and expiring share links.',
    route:
      '/api/v2/adv_notebook/client-facing-branded-read-only-research-microsites',
    defaultPayload: {
      microsite_title: '2026 Enterprise AI Governance Briefing',
      slug: 'enterprise-ai-governance-2026',
      read_only: true,
      brand_theme: {
        organization_name: 'StrataIQ Advisory',
        primary_color_hex: '#0F172A',
        accent_color_hex: '#2563EB',
        logo_url: 'https://assets.example.com/strataiq-logo.svg',
      },
      access_policy: {
        visibility: 'token_gated',
        watermark_viewer_email: true,
        allow_pdf_download: true,
        expires_in_days: 30,
      },
      published_modules: [
        {
          module_id: 'mod-exec-memo',
          title: 'Executive Briefing Memo',
          source_notebook_id: 'nb-q4-rag-review',
          include_citation_drawer: true,
        },
        {
          module_id: 'mod-dd-table',
          title: 'Vendor Compliance Matrix',
          source_notebook_id: 'nb-q4-ma-diligence',
          include_citation_drawer: true,
        },
      ],
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed',
    },
  },
] as const

export function Batch13StudioPanel({
  sharedAuthCredential,
  onAuthCredentialChange,
}: ProdStudioBatchPanelProps = {}) {
  return (
    <ProdStudioEnginePanel
      batchNumber={13}
      title="Batch 13 · Publishing, Briefs, CRDT, ReBAC & Microsites (R41-F61 – R41-F65)"
      subtitle="Publication-grade R01 PDF/LaTeX/BibTeX/RIS export, executive briefing memos and redlined policy briefs, R11 multiplayer CRDT note pins, granular R22 ReBAC source-level permissions, and branded read-only research microsites."
      engines={BATCH13_ENGINES}
      sharedAuthCredential={sharedAuthCredential}
      onAuthCredentialChange={onAuthCredentialChange}
    />
  )
}
