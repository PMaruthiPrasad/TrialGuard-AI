import { useState } from 'react'
import type { Evidence, Finding } from '@/types'
import {
  ClassificationBadge,
  SeverityDot,
  ValidationBadge,
  cn,
} from '@/components/primitives'

/**
 * A single piece of retrieved evidence.
 *
 * The page label comes from the backend, which emits "Page unavailable" for formats
 * that carry no page information. A page number is never invented here.
 */
export function EvidenceCard({
  evidence,
  compact,
}: {
  evidence: Evidence
  compact?: boolean
}) {
  const [open, setOpen] = useState(false)
  const text = evidence.quoted_text ?? ''
  const truncated = text.length > 260

  if (!evidence.resolved) {
    return (
      <div className="rounded-lg border border-alarm-500/30 bg-alarm-500/8 px-3.5 py-2.5">
        <p className="text-xs font-medium text-alarm-400">Unresolved citation</p>
        <p className="mt-1 font-mono text-[11px] text-mist-400">
          chunk {evidence.chunk_id}
        </p>
        <p className="mt-1 text-[11px] text-mist-500">
          This chunk id does not exist in the indexed corpus, so nothing may rely on it.
        </p>
      </div>
    )
  }

  return (
    <div className="panel-inset overflow-hidden">
      <button
        onClick={() => setOpen((value) => !value)}
        className="flex w-full items-start gap-3 px-3.5 py-2.5 text-left hover:bg-ink-800"
      >
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-x-2.5 gap-y-1 text-xs">
            <span className="font-medium text-mist-200">{evidence.document_name}</span>
            <span
              className={cn(
                'text-mist-500',
                evidence.page_number == null && 'italic',
              )}
            >
              {evidence.page_display}
            </span>
            {evidence.section && (
              <span className="text-mist-500">
                Section: <span className="text-mist-400">{evidence.section}</span>
              </span>
            )}
          </div>
          <p className="mt-1 font-mono text-[10px] text-mist-500">
            chunk {evidence.chunk_id?.slice(0, 8)}…
            {evidence.relevance_score != null &&
              ` · relevance ${evidence.relevance_score.toFixed(3)}`}
          </p>
          {!compact && (
            <blockquote className="mt-2 border-l-2 border-ink-600 pl-3 text-xs leading-relaxed text-mist-300">
              {open || !truncated ? text : `${text.slice(0, 260)}…`}
            </blockquote>
          )}
        </div>
        {truncated && !compact && (
          <span className="shrink-0 text-[11px] text-mist-500">
            {open ? 'less' : 'more'}
          </span>
        )}
      </button>
    </div>
  )
}

export function FindingCard({
  finding,
  evidenceById,
}: {
  finding: Finding
  evidenceById: Map<string, Evidence>
}) {
  const [open, setOpen] = useState(false)
  const cited = finding.evidence_ids
    .map((id) => evidenceById.get(id))
    .filter((item): item is Evidence => Boolean(item))

  const wasDowngraded =
    finding.original_classification != null &&
    finding.original_classification !== finding.classification

  return (
    <div className="panel overflow-hidden">
      <div className="px-4 py-3">
        <div className="flex flex-wrap items-center gap-2">
          <SeverityDot severity={finding.severity} />
          <span className="text-[11px] uppercase tracking-wider text-mist-500">
            {finding.category.replace(/_/g, ' ')}
          </span>
          <ClassificationBadge value={finding.classification} />
          {finding.validation_status && (
            <ValidationBadge value={finding.validation_status} />
          )}
          <span className="ml-auto font-mono text-[11px] text-mist-500">
            {finding.source_agent}
          </span>
        </div>

        <p className="mt-2 text-sm leading-relaxed text-mist-200">{finding.finding}</p>

        {finding.rationale && (
          <p className="mt-1.5 text-xs text-mist-500">{finding.rationale}</p>
        )}

        {wasDowngraded && (
          <p className="mt-2 rounded border border-caution-500/25 bg-caution-500/8 px-2.5 py-1.5 text-[11px] text-caution-500">
            Downgraded from {finding.original_classification} to {finding.classification}{' '}
            by deterministic validation.
            {finding.validation_notes.length > 0 && ` ${finding.validation_notes[0]}`}
          </p>
        )}

        <button
          onClick={() => setOpen((value) => !value)}
          className="mt-2.5 text-xs text-signal-400 hover:text-signal-500"
        >
          {cited.length === 0
            ? 'No supporting evidence'
            : `${open ? 'Hide' : 'Show'} ${cited.length} evidence item${cited.length === 1 ? '' : 's'}`}
        </button>
      </div>

      {open && cited.length > 0 && (
        <div className="animate-slide-in space-y-2 border-t border-ink-700 bg-ink-950/40 px-4 py-3">
          {cited.map((evidence) => (
            <EvidenceCard key={evidence.id} evidence={evidence} />
          ))}
        </div>
      )}
    </div>
  )
}
