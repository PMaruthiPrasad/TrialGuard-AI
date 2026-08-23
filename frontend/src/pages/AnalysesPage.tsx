import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { api } from '@/services/api'
import type { AnalysisSummary } from '@/types'
import {
  AnalysisStatusBadge,
  EmptyState,
  ErrorNotice,
  ImpactBadge,
  Panel,
  Spinner,
  formatCost,
  formatDateTime,
  formatDuration,
  formatPercent,
} from '@/components/primitives'

export function AnalysesPage() {
  const [analyses, setAnalyses] = useState<AnalysisSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  const load = () => {
    setLoading(true)
    api
      .listAnalyses()
      .then((data) => {
        setAnalyses(data.analyses)
        setError(null)
      })
      .catch((cause) =>
        setError(cause instanceof Error ? cause.message : 'Could not load analyses'),
      )
      .finally(() => setLoading(false))
  }

  useEffect(load, [])

  return (
    <div className="space-y-6">
      <header className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold tracking-tight text-mist-100">Analyses</h1>
          <p className="mt-1 text-sm text-mist-500">
            Every run keeps its full execution trace, so a completed analysis can be
            audited long after it finished.
          </p>
        </div>
        <Link
          to="/new"
          className="shrink-0 rounded-md bg-signal-500 px-3.5 py-2 text-sm font-medium text-white hover:bg-signal-600"
        >
          New analysis
        </Link>
      </header>

      {error && <ErrorNotice message={error} onRetry={load} />}

      <Panel title="All analyses" subtitle={`${analyses.length} total`}>
        {loading && analyses.length === 0 ? (
          <Spinner label="Loading analyses…" />
        ) : analyses.length === 0 ? (
          <EmptyState
            title="No analyses yet"
            description="Describe a proposed change and the agents will investigate it against your indexed documents."
            action={
              <Link
                to="/new"
                className="rounded-md bg-signal-500 px-3.5 py-2 text-sm font-medium text-white hover:bg-signal-600"
              >
                Start one
              </Link>
            }
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-ink-700 text-left text-[11px] uppercase tracking-wider text-mist-500">
                  <th className="pb-2.5 pr-4 font-medium">Change</th>
                  <th className="pb-2.5 pr-4 font-medium">Status</th>
                  <th className="pb-2.5 pr-4 font-medium">Impact</th>
                  <th className="pb-2.5 pr-4 font-medium">Grounding</th>
                  <th className="pb-2.5 pr-4 font-medium">Duration</th>
                  <th className="pb-2.5 pr-4 font-medium">Tokens</th>
                  <th className="pb-2.5 pr-4 font-medium">Cost</th>
                  <th className="pb-2.5 font-medium">Created</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink-800">
                {analyses.map((analysis) => (
                  <tr key={analysis.id} className="hover:bg-ink-850">
                    <td className="max-w-md py-3 pr-4">
                      <Link
                        to={`/analyses/${analysis.id}`}
                        className="block truncate text-mist-200 hover:text-signal-400"
                      >
                        {analysis.change_description}
                      </Link>
                      <p className="mt-0.5 font-mono text-[10px] text-mist-500">
                        {analysis.provider ?? '—'} · {analysis.model ?? '—'}
                      </p>
                    </td>
                    <td className="py-3 pr-4">
                      <AnalysisStatusBadge status={analysis.status} />
                    </td>
                    <td className="py-3 pr-4">
                      {analysis.overall_impact ? (
                        <ImpactBadge level={analysis.overall_impact} />
                      ) : (
                        <span className="text-mist-500">—</span>
                      )}
                    </td>
                    <td className="py-3 pr-4 font-mono text-mist-300 tabular-nums">
                      {formatPercent(analysis.grounding_score)}
                    </td>
                    <td className="py-3 pr-4 font-mono text-mist-400 tabular-nums">
                      {formatDuration(analysis.duration_seconds)}
                    </td>
                    <td className="py-3 pr-4 font-mono text-mist-400 tabular-nums">
                      {analysis.total_tokens.toLocaleString()}
                    </td>
                    <td className="py-3 pr-4 font-mono text-[11px] text-mist-400">
                      {formatCost(analysis.estimated_cost, analysis.cost_available)}
                    </td>
                    <td className="py-3 text-xs text-mist-500">
                      {formatDateTime(analysis.created_at)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Panel>
    </div>
  )
}
