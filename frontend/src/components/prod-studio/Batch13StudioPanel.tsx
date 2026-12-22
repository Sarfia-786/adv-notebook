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

export const BATCH13_ENGINES: readonly EngineConfig<Batch13EngineId>[] = [
  {
    id: 'R41-F61',
    shortLabel: 'R41-F61 Publication Export',
    name: 'Publication-Grade R01 PDF, LaTeX, BibTeX & RIS Export',
    description:
      'Compiles citation-verified notebooks into R01-style print PDFs, LaTeX manuscripts, BibTeX bibliographies, and RIS reference bundles.',
    route:
      '/api/v2/adv_notebook/publication-grade-r01-pdf-latex-bibtex-ris-export',
    defaultPayload: {
      title: 'Literature review',
      body_markdown: '## Methods\nCompare replication across studies.'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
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
      title: 'Evidence review',
      executive_summary: 'Replication evidence differs across sites.',
      key_recommendations: [
        'Review methods'
      ],
      source_ids: [
        'review'
      ]
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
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
      title: 'Discussion notes'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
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
      notebook_id: 'literature',
      policy_name: 'Review sources',
      chunks: [
        {
          source_id: 'overview',
          chunk_id: 'summary',
          text: 'Study methods'
        }
      ]
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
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
      title: 'Client briefing'
    },
    defaultUpdatePatch: {
      expected_version: 1,
      status_override: 'completed'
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
