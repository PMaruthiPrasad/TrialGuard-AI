import { useMemo } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useAnalysisStream } from '@/hooks/useAnalysisStream'
import { AGENT_ORDER } from '@/types'
import { AgentCard } from '@/components/AgentCard'
import { ExecutionTimeline, ProgressLog } from '@/components/ExecutionTimeline'
import {
  AnalysisStatusBadge,
  ErrorNotice,
  ImpactBadge,
  MetricBar,
  Panel,
  Spinner,
  StatCard,
  cn,
  formatCost,
  formatDuration,
  formatPercent,
} from '@/components/primitives'

export function AnalysisExecutionPage() {
  const { id } = useParams<{ id: string }>()
  const { events, detail, connected, finished, error, loading } = useAnalysisStream(id)

  // An agent is shown as running once its start event arrives but before the run
  // row exists in the database.
  const runningAgents = useMemo(() => {
    const started = new Set<string>()
    for (const event of events) {
      if (!event.agent_name) continue
      if (event.event_type === 'agent_started') started.add(event.agent_name)
      if (event.event_type === 'agent_completed' || event.event_type === 'agent_failed') {
        started.delete(event.agent_name)
      }
    }
    return started
  }, [events])

  if (loading && !detail) return <Spinner label="Loading analysis…" />
  if (error && !detail) return <ErrorNotice message={error} />
  if (!detail) return null

  const runs = detail.agent_runs
  const runLookup = new Map(runs.map((run) => [run.agent_name, run]))

  const metrics = detail.metrics ?? {}
  const validation = detail.validation

  return (
    <div className="space-y-6">
      {/* 1. Change description ------------------------------------------- */}
      <header className="space-y-3">
        <div className="flex flex-wrap items-center gap-3">
          <Link to="/analyses" className="text-sm text-mist-500 hover:text-mist-300">
            ← Analyses
          </Link>
          <AnalysisStatusBadge status={detail.status} />
          {detail.overall_impact && <ImpactBadge level={detail.overall_impact} />}
          {!finished && (
            <span
              className={cn(
                'inline-flex items-center gap-1.5 text-[11px]',
                connected ? 'text-verdict-400' : 'text-caution-500',
              )}
            >
              <span className="h-1.5 w-1.5 rounded-full bg-current animate-pulse-ring" />
              {connected ? 'live event stream' : 'reconnecting…'}
            </span>
          )}
          {finished && detail.status !== 'FAILED' && (
            <Link
              to={`/analyses/${detail.id}/report`}
              className="ml-auto rounded-md bg-signal-500 px-3.5 py-1.5 text-sm font-medium text-white hover:bg-signal-600"
            >
              View report →
            </Link>
          )}
        </div>

        <Panel title="Change description">
          <p className="text-sm leading-relaxed text-mist-200">
            {detail.change_description}
          </p>
          <p className="mt-2.5 font-mono text-[11px] text-mist-500">
            {detail.provider ?? '—'} · {detail.model ?? '—'} ·{' '}
            {detail.document_ids.length > 0
              ? `${detail.document_ids.length} document(s) in scope`
              : 'all indexed documents'}
          </p>
          {detail.error && (
            <div className="mt-3">
              <ErrorNotice message={detail.error} />
            </div>
          )}
        </Panel>
      </header>

      {/* 3. Execution metrics -------------------------------------------- */}
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-6">
        <StatCard
          label="Actual Duration"
          value={formatDuration(metrics.total_duration_seconds ?? detail.duration_seconds)}
        />
        <StatCard
          label="Sequential Estimate"
          value={formatDuration(metrics.sequential_estimate_seconds)}
          hint="sum of agent durations"
        />
        <StatCard
          label="Parallel Time Saved"
          value={formatDuration(metrics.parallel_time_saved_seconds)}
          hint="measured, not modelled"
          tone={(metrics.parallel_time_saved_seconds ?? 0) > 0 ? 'good' : 'neutral'}
        />
        <StatCard
          label="Total Tokens"
          value={(metrics.total_tokens ?? detail.total_tokens).toLocaleString()}
        />
        <StatCard
          label="Estimated Cost"
          value={formatCost(metrics.estimated_cost, metrics.cost_available ?? true)}
        />
        <StatCard
          label="Grounding Score"
          value={formatPercent(metrics.grounding_score ?? detail.grounding_score)}
          tone={
            (metrics.grounding_score ?? 0) >= 0.8
              ? 'good'
              : (metrics.grounding_score ?? 0) >= 0.5
                ? 'warn'
                : 'bad'
          }
        />
      </div>

      <div className="grid gap-6 lg:grid-cols-3">
        {/* 2. Agent workflow --------------------------------------------- */}
        <div className="space-y-3 lg:col-span-2">
          <h2 className="text-sm font-semibold tracking-wide text-mist-100">
            Agent Workflow
          </h2>
          {AGENT_ORDER.map((agent) => (
            <AgentCard
              key={agent}
              agentName={agent}
              run={runLookup.get(agent)}
              running={runningAgents.has(agent)}
            />
          ))}
        </div>

        <div className="space-y-6">
          {/* 10. Validation metrics ------------------------------------- */}
          <Panel
            title="Validation"
            subtitle="Computed in Python, not by a model"
          >
            {validation ? (
              <div className="space-y-4">
                <MetricBar label="Grounding score" value={validation.grounding_score} />
                <MetricBar label="Citation coverage" value={validation.citation_coverage} />
                <MetricBar
                  label="Evidence validation rate"
                  value={validation.evidence_validation_rate}
                />

                <dl className="grid grid-cols-2 gap-y-2 pt-1 text-xs">
                  {[
                    ['Validated', validation.validated_finding_count],
                    ['Partially validated', validation.partially_validated_count],
                    ['Unsupported claims', validation.unsupported_claim_count],
                    ['Downgraded', validation.downgraded_count],
                    ['Citations resolved', `${validation.resolved_citations}/${validation.total_citations}`],
                    ['Total findings', validation.total_findings],
                  ].map(([term, value]) => (
                    <div key={String(term)} className="flex justify-between pr-3">
                      <dt className="text-mist-500">{term}</dt>
                      <dd className="font-mono text-mist-200 tabular-nums">{value}</dd>
                    </div>
                  ))}
                </dl>

                {validation.summary && (
                  <p className="border-t border-ink-700 pt-3 text-xs leading-relaxed text-mist-400">
                    {validation.summary}
                  </p>
                )}
              </div>
            ) : (
              <p className="py-4 text-center text-sm text-mist-500">
                Validation has not run yet.
              </p>
            )}
          </Panel>

          <Panel title="Agent execution">
            <dl className="space-y-2 text-xs">
              {[
                ['Agents succeeded', `${metrics.agents_succeeded ?? 0}/${metrics.agents_total ?? 0}`],
                ['Success rate', formatPercent(metrics.agent_success_rate)],
                ['Tool calls', metrics.tool_call_count ?? 0],
                ['Tool calls denied', metrics.tool_denied_count ?? 0],
                ['Retries', metrics.retry_count ?? 0],
              ].map(([term, value]) => (
                <div key={String(term)} className="flex justify-between">
                  <dt className="text-mist-500">{term}</dt>
                  <dd className="font-mono text-mist-200 tabular-nums">{value}</dd>
                </div>
              ))}
            </dl>
            {(metrics.notes ?? []).length > 0 && (
              <ul className="mt-3 space-y-1 border-t border-ink-700 pt-3">
                {metrics.notes!.map((note) => (
                  <li key={note} className="text-[11px] text-mist-500">
                    {note}
                  </li>
                ))}
              </ul>
            )}
          </Panel>
        </div>
      </div>

      {/* 4. Execution timeline ------------------------------------------- */}
      <Panel
        title="Execution Timeline"
        subtitle="Bars are drawn from recorded start and finish times; overlap means real concurrency"
      >
        <ExecutionTimeline runs={runs} />
      </Panel>

      {/* 5. Progress log -------------------------------------------------- */}
      <Panel title="Progress Log" subtitle={`${events.length} events`}>
        <ProgressLog events={events} />
      </Panel>
    </div>
  )
}
