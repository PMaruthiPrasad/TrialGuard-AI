import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { api } from '@/services/api'
import type { Evidence, ReportResponse } from '@/types'
import { EvidenceCard, FindingCard } from '@/components/EvidenceCard'
import {
  ErrorNotice,
  ImpactBadge,
  MetricBar,
  Panel,
  Spinner,
  cn,
  formatDateTime,
  formatPercent,
} from '@/components/primitives'

function ListSection({
  title,
  items,
  emptyText = 'Nothing identified.',
  ordered,
}: {
  title: string
  items: string[]
  emptyText?: string
  ordered?: boolean
}) {
  const List = ordered ? 'ol' : 'ul'
  return (
    <Panel title={title}>
      {items.length === 0 ? (
        <p className="text-sm text-mist-500">{emptyText}</p>
      ) : (
        <List className={cn('space-y-2', ordered && 'list-inside list-decimal')}>
          {items.map((item, index) => (
            <li key={index} className="flex gap-2.5 text-sm leading-relaxed text-mist-300">
              {!ordered && <span className="mt-1.5 text-mist-500">•</span>}
              <span>{item}</span>
            </li>
          ))}
        </List>
      )}
    </Panel>
  )
}

/** Section 2: the impact map, drawn as an indented tree. */
function ImpactMap({ nodes }: { nodes: { area: string; children: string[] }[] }) {
  if (nodes.length === 0) {
    return <p className="text-sm text-mist-500">No impact map was produced.</p>
  }
  return (
    <div className="space-y-5">
      {nodes.map((node) => (
        <div key={node.area}>
          <p className="text-sm font-medium capitalize text-mist-100">
            {node.area.replace(/_/g, ' ')}
          </p>
          <ul className="mt-1.5 ml-2 border-l border-ink-600">
            {node.children.map((child) => (
              <li key={child} className="relative pl-5 py-1">
                <span className="absolute left-0 top-1/2 h-px w-4 bg-ink-600" />
                <span className="text-sm text-mist-300">{child}</span>
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  )
}

function ConfidenceColumn({
  title,
  tone,
  items,
  note,
}: {
  title: string
  tone: 'good' | 'info' | 'muted'
  items: string[]
  note: string
}) {
  const styles =
    tone === 'good'
      ? 'border-verdict-500/30 bg-verdict-500/6'
      : tone === 'info'
        ? 'border-signal-500/30 bg-signal-500/6'
        : 'border-ink-600 bg-ink-850'
  const heading =
    tone === 'good' ? 'text-verdict-400' : tone === 'info' ? 'text-signal-400' : 'text-mist-400'

  return (
    <div className={cn('rounded-lg border p-4', styles)}>
      <h3 className={cn('text-xs font-semibold uppercase tracking-wider', heading)}>
        {title} ({items.length})
      </h3>
      <p className="mt-1 text-[11px] text-mist-500">{note}</p>
      {items.length === 0 ? (
        <p className="mt-3 text-xs text-mist-500">None.</p>
      ) : (
        <ul className="mt-3 space-y-2">
          {items.map((item, index) => (
            <li key={index} className="text-xs leading-relaxed text-mist-300">
              • {item}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

export function ReportPage() {
  const { id } = useParams<{ id: string }>()
  const [data, setData] = useState<ReportResponse | null>(null)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    if (!id) return
    setLoading(true)
    api
      .getReport(id)
      .then(setData)
      .catch((cause) =>
        setError(cause instanceof Error ? cause.message : 'Could not load the report'),
      )
      .finally(() => setLoading(false))
  }, [id])

  if (loading) return <Spinner label="Loading report…" />
  if (error) return <ErrorNotice message={error} />
  if (!data) return null

  const report = data.report
  const validation = data.validation
  const evidenceById = new Map<string, Evidence>(data.evidence.map((e) => [e.id, e]))
  const resolvedEvidence = data.evidence.filter((e) => e.resolved)
  const unresolvedEvidence = data.evidence.filter((e) => !e.resolved)

  return (
    <div className="space-y-6">
      <div className="flex items-center gap-3">
        <Link to={`/analyses/${data.analysis_id}`} className="text-sm text-mist-500 hover:text-mist-300">
          ← Execution
        </Link>
      </div>

      {/* Header ---------------------------------------------------------- */}
      <header className="panel px-6 py-6">
        <p className="text-[11px] font-semibold uppercase tracking-[0.18em] text-signal-500">
          Trial Change Impact Report
        </p>
        <h1 className="mt-2.5 text-lg font-semibold leading-relaxed text-mist-100">
          {data.change_description}
        </h1>

        <div className="mt-5 flex flex-wrap items-center gap-x-8 gap-y-4">
          <div>
            <p className="text-[11px] uppercase tracking-wider text-mist-500">
              Overall Impact
            </p>
            <div className="mt-1.5">
              {data.overall_impact ? (
                <ImpactBadge level={data.overall_impact} large />
              ) : (
                <span className="text-mist-500">—</span>
              )}
            </div>
          </div>
          <div>
            <p className="text-[11px] uppercase tracking-wider text-mist-500">
              Grounding Score
            </p>
            <p className="mt-1.5 text-xl font-semibold text-mist-100 tabular-nums">
              {formatPercent(data.grounding_score)}
            </p>
          </div>
          <div>
            <p className="text-[11px] uppercase tracking-wider text-mist-500">Confidence</p>
            <p className="mt-1.5 text-xl font-semibold text-mist-100 tabular-nums">
              {data.confidence != null ? data.confidence.toFixed(2) : '—'}
            </p>
          </div>
          <div className="min-w-0">
            <p className="text-[11px] uppercase tracking-wider text-mist-500">
              Affected Areas
            </p>
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {(report?.affected_areas ?? []).length === 0 ? (
                <span className="text-sm text-mist-500">—</span>
              ) : (
                report!.affected_areas.map((area) => (
                  <span
                    key={area}
                    className="rounded border border-ink-600 bg-ink-800 px-2 py-0.5 text-[11px] capitalize text-mist-300"
                  >
                    {area.replace(/_/g, ' ')}
                  </span>
                ))
              )}
            </div>
          </div>
          <div className="ml-auto text-right">
            <p className="text-[11px] uppercase tracking-wider text-mist-500">Generated</p>
            <p className="mt-1.5 text-xs text-mist-400">
              {formatDateTime(data.generated_at)}
            </p>
          </div>
        </div>

        <p className="mt-5 border-t border-ink-700 pt-4 text-xs text-mist-500">
          {data.disclaimer}
        </p>
      </header>

      {!report ? (
        <ErrorNotice message="This analysis did not produce a report." />
      ) : (
        <>
          {/* 1. Executive summary --------------------------------------- */}
          <Panel title="1 · Executive Summary">
            <p className="text-sm leading-relaxed text-mist-200">
              {report.executive_summary}
            </p>
          </Panel>

          {/* 2. Impact map ----------------------------------------------- */}
          <Panel title="2 · Impact Map">
            <ImpactMap nodes={report.impact_map} />
          </Panel>

          {/* 3. Affected requirements ------------------------------------ */}
          <ListSection
            title="3 · Affected Requirements"
            items={report.affected_requirements}
          />

          {/* 4. Risk assessment ------------------------------------------ */}
          <ListSection title="4 · Risk Assessment" items={report.risk_assessment} />

          {/* Findings ----------------------------------------------------- */}
          <Panel
            title="Findings"
            subtitle={`${data.findings.length} finding(s), each carrying its validation verdict`}
          >
            {data.findings.length === 0 ? (
              <p className="text-sm text-mist-500">No findings were produced.</p>
            ) : (
              <div className="space-y-3">
                {data.findings.map((finding) => (
                  <FindingCard
                    key={finding.id}
                    finding={finding}
                    evidenceById={evidenceById}
                  />
                ))}
              </div>
            )}
          </Panel>

          {/* 5. Evidence -------------------------------------------------- */}
          <Panel
            title="5 · Evidence"
            subtitle={`${resolvedEvidence.length} passage(s) retrieved from the uploaded documents`}
          >
            {data.evidence.length === 0 ? (
              <p className="text-sm text-mist-500">
                No evidence was retrieved for this analysis.
              </p>
            ) : (
              <div className="space-y-2">
                {resolvedEvidence.map((evidence) => (
                  <EvidenceCard key={evidence.id} evidence={evidence} />
                ))}
                {unresolvedEvidence.length > 0 && (
                  <>
                    <p className="pt-3 text-xs font-medium text-alarm-400">
                      {unresolvedEvidence.length} citation(s) could not be resolved
                    </p>
                    {unresolvedEvidence.map((evidence) => (
                      <EvidenceCard key={evidence.id} evidence={evidence} />
                    ))}
                  </>
                )}
              </div>
            )}
          </Panel>

          {/* 6-8. Actions -------------------------------------------------- */}
          <ListSection
            title="6 · Recommended Validation Tests"
            items={report.recommended_validation_tests}
            ordered
          />
          <ListSection title="7 · Documentation Impact" items={report.documentation_impact} />
          <ListSection
            title="8 · Engineering & Operational Actions"
            items={report.engineering_actions}
          />

          {/* 9. Confidence & evidence -------------------------------------- */}
          <Panel
            title="9 · Confidence & Evidence"
            subtitle="Classification is assigned by deterministic Python validation, not by the model"
          >
            <div className="grid gap-4 md:grid-cols-3">
              <ConfidenceColumn
                title="Confirmed"
                tone="good"
                items={report.confirmed_points}
                note="Directly supported by a cited passage that resolves."
              />
              <ConfidenceColumn
                title="Inferred"
                tone="info"
                items={report.inferred_points}
                note="Strongly suggested by the evidence but not stated verbatim."
              />
              <ConfidenceColumn
                title="Uncertain"
                tone="muted"
                items={report.uncertain_points}
                note="The retrieved evidence is insufficient."
              />
            </div>
            <p className="mt-4 border-t border-ink-700 pt-4 text-sm text-mist-300">
              <span className="text-mist-500">Evidence sufficiency: </span>
              {report.evidence_sufficiency}
            </p>
          </Panel>

          {/* 10. Validation metrics ----------------------------------------- */}
          <Panel
            title="10 · Validation Metrics"
            subtitle="Engineering evaluation metrics — not a claim of clinical validity"
          >
            {validation ? (
              <div className="grid gap-6 md:grid-cols-2">
                <div className="space-y-4">
                  <MetricBar label="Grounding score" value={validation.grounding_score} />
                  <MetricBar
                    label="Citation coverage"
                    value={validation.citation_coverage}
                  />
                  <MetricBar
                    label="Evidence validation rate"
                    value={validation.evidence_validation_rate}
                  />
                  <MetricBar
                    label="Agent success rate"
                    value={data.metrics.agent_success_rate ?? 0}
                  />
                </div>
                <dl className="space-y-2 text-sm">
                  {[
                    ['Total findings', validation.total_findings],
                    ['Validated findings', validation.validated_finding_count],
                    ['Partially validated', validation.partially_validated_count],
                    ['Unsupported claims', validation.unsupported_claim_count],
                    ['Downgraded by validator', validation.downgraded_count],
                    [
                      'Citations resolved',
                      `${validation.resolved_citations} / ${validation.total_citations}`,
                    ],
                    ['Total tokens', (data.metrics.total_tokens ?? 0).toLocaleString()],
                  ].map(([term, value]) => (
                    <div
                      key={String(term)}
                      className="flex justify-between border-b border-ink-800 pb-2"
                    >
                      <dt className="text-mist-500">{term}</dt>
                      <dd className="font-mono text-mist-200 tabular-nums">{value}</dd>
                    </div>
                  ))}
                </dl>

                {validation.key_gaps.length > 0 && (
                  <div className="md:col-span-2">
                    <h4 className="text-[11px] font-medium uppercase tracking-wider text-mist-500">
                      Evidence gaps
                    </h4>
                    <ul className="mt-2 space-y-1.5">
                      {validation.key_gaps.map((gap, index) => (
                        <li key={index} className="text-xs text-mist-400">
                          • {gap}
                        </li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            ) : (
              <p className="text-sm text-mist-500">No validation report is available.</p>
            )}
          </Panel>
        </>
      )}
    </div>
  )
}
