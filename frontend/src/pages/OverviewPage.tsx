import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '@/services/api'
import type { AnalysisSummary, Overview } from '@/types'
import {
  AnalysisStatusBadge,
  ErrorNotice,
  ImpactBadge,
  Panel,
  Spinner,
  StatCard,
  formatDateTime,
  formatPercent,
} from '@/components/primitives'

export function OverviewPage() {
  const [overview, setOverview] = useState<Overview | null>(null)
  const [recent, setRecent] = useState<AnalysisSummary[]>([])
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  const load = () => {
    setLoading(true)
    setError(null)
    Promise.all([api.overview(), api.listAnalyses()])
      .then(([stats, analyses]) => {
        setOverview(stats)
        setRecent(analyses.analyses.slice(0, 6))
      })
      .catch((cause) =>
        setError(cause instanceof Error ? cause.message : 'Could not load the overview'),
      )
      .finally(() => setLoading(false))
  }

  useEffect(load, [])

  if (loading && !overview) return <Spinner label="Loading overview…" />
  if (error) return <ErrorNotice message={error} onRetry={load} />
  if (!overview) return null

  const groundingTone =
    overview.average_grounding_score == null
      ? 'neutral'
      : overview.average_grounding_score >= 0.8
        ? 'good'
        : overview.average_grounding_score >= 0.5
          ? 'warn'
          : 'bad'

  return (
    <div className="space-y-7">
      <header>
        <h1 className="text-xl font-semibold tracking-tight text-mist-100">Overview</h1>
        <p className="mt-1 text-sm text-mist-500">
          Multiple specialised agents investigate a proposed change, retrieve evidence
          through controlled tools, and pass every finding through deterministic
          validation before a report is produced.
        </p>
      </header>

      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Total Documents"
          value={String(overview.total_documents)}
          hint={`${overview.indexed_documents} indexed`}
        />
        <StatCard
          label="Total Analyses"
          value={String(overview.total_analyses)}
          hint={`${overview.completed_analyses} completed`}
        />
        <StatCard
          label="Avg Grounding Score"
          value={formatPercent(overview.average_grounding_score)}
          hint="supported findings / total findings"
          tone={groundingTone}
        />
        <StatCard
          label="Avg Agent Success Rate"
          value={formatPercent(overview.average_agent_success_rate)}
          hint={`${overview.total_tokens.toLocaleString()} tokens used`}
          tone={
            overview.average_agent_success_rate === 1
              ? 'good'
              : overview.average_agent_success_rate == null
                ? 'neutral'
                : 'warn'
          }
        />
      </div>

      <Panel
        title="Recent analyses"
        actions={
          <Link
            to="/new"
            className="rounded-md bg-signal-500 px-3 py-1.5 text-xs font-medium text-white hover:bg-signal-600"
          >
            New analysis
          </Link>
        }
      >
        {recent.length === 0 ? (
          <p className="py-6 text-center text-sm text-mist-500">
            No analyses yet. Upload a document, then describe a proposed change.
          </p>
        ) : (
          <ul className="divide-y divide-ink-700">
            {recent.map((analysis) => (
              <li key={analysis.id}>
                <Link
                  to={`/analyses/${analysis.id}`}
                  className="-mx-2 flex items-start gap-4 rounded-md px-2 py-3 hover:bg-ink-850"
                >
                  <div className="min-w-0 flex-1">
                    <p className="truncate text-sm text-mist-200">
                      {analysis.change_description}
                    </p>
                    <p className="mt-1 text-xs text-mist-500">
                      {formatDateTime(analysis.created_at)}
                      {analysis.provider && ` · ${analysis.provider}`}
                    </p>
                  </div>
                  <div className="flex shrink-0 items-center gap-2">
                    {analysis.overall_impact && (
                      <ImpactBadge level={analysis.overall_impact} />
                    )}
                    <span className="w-11 text-right font-mono text-xs text-mist-400 tabular-nums">
                      {formatPercent(analysis.grounding_score)}
                    </span>
                    <AnalysisStatusBadge status={analysis.status} />
                  </div>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      <Panel title="How an analysis runs">
        <ol className="grid gap-3 text-sm md:grid-cols-2">
          {[
            ['Planner', 'Converts the change into a structured investigation plan.'],
            [
              'Evidence, Impact and Risk agents',
              'Run concurrently, each retrieving its own evidence through the search tool.',
            ],
            [
              'Deterministic validation',
              'Python resolves every cited chunk and downgrades anything unsupported.',
            ],
            [
              'Final Reviewer',
              'Has no retrieval tools; it may only synthesise what was validated.',
            ],
          ].map(([title, body], index) => (
            <li key={title} className="panel-inset flex gap-3 px-4 py-3">
              <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-ink-700 font-mono text-[11px] text-mist-400">
                {index + 1}
              </span>
              <div>
                <p className="font-medium text-mist-200">{title}</p>
                <p className="mt-0.5 text-xs text-mist-500">{body}</p>
              </div>
            </li>
          ))}
        </ol>
      </Panel>
    </div>
  )
}
