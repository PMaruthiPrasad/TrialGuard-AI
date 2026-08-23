import { useState } from 'react'
import type { AgentRun, AgentStatus } from '@/types'
import { AGENT_DESCRIPTIONS, AGENT_LABELS } from '@/types'
import {
  AgentStatusBadge,
  cn,
  formatCost,
  formatDuration,
  formatTokens,
} from '@/components/primitives'

interface Props {
  agentName: string
  run: AgentRun | undefined
  /** True when an agent_started event has arrived but the run row is not written yet. */
  running: boolean
}

export function AgentCard({ agentName, run, running }: Props) {
  const [expanded, setExpanded] = useState(false)

  const status: AgentStatus = run?.status ?? (running ? 'RUNNING' : 'PENDING')
  const label = AGENT_LABELS[agentName] ?? agentName

  return (
    <div
      className={cn(
        'panel overflow-hidden transition-colors',
        status === 'RUNNING' && 'border-signal-500/40',
        status === 'FAILED' && 'border-alarm-500/40',
        status === 'TIMEOUT' && 'border-caution-500/40',
      )}
    >
      <button
        onClick={() => setExpanded((value) => !value)}
        disabled={!run}
        className={cn(
          'flex w-full items-start gap-3 px-4 py-3 text-left',
          run && 'hover:bg-ink-850',
        )}
      >
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2">
            <span className="text-sm font-medium text-mist-100">{label}</span>
            <AgentStatusBadge status={status} />
            {run && run.retries > 0 && (
              <span className="rounded bg-caution-500/12 px-1.5 py-0.5 text-[10px] text-caution-500">
                {run.retries} retr{run.retries === 1 ? 'y' : 'ies'}
              </span>
            )}
          </div>
          <p className="mt-1 text-xs text-mist-500">{AGENT_DESCRIPTIONS[agentName]}</p>

          <dl className="mt-2.5 flex flex-wrap gap-x-5 gap-y-1 font-mono text-[11px] text-mist-400 tabular-nums">
            <div className="flex gap-1.5">
              <dt className="text-mist-500">dur</dt>
              <dd>{formatDuration(run?.duration_seconds)}</dd>
            </div>
            <div className="flex gap-1.5">
              <dt className="text-mist-500">tok</dt>
              <dd>{run ? formatTokens(run.total_tokens) : '—'}</dd>
            </div>
            <div className="flex gap-1.5">
              <dt className="text-mist-500">conf</dt>
              <dd>{run?.confidence != null ? run.confidence.toFixed(2) : '—'}</dd>
            </div>
            <div className="flex gap-1.5">
              <dt className="text-mist-500">tools</dt>
              <dd>{run ? run.tool_calls.length : '—'}</dd>
            </div>
          </dl>

          {run?.error && (
            <p className="mt-2 rounded border border-alarm-500/25 bg-alarm-500/8 px-2.5 py-1.5 text-[11px] text-alarm-400">
              {run.error}
            </p>
          )}
        </div>
        {run && (
          <span
            className={cn(
              'mt-1 shrink-0 text-mist-500 transition-transform',
              expanded && 'rotate-90',
            )}
          >
            ›
          </span>
        )}
      </button>

      {expanded && run && (
        <div className="animate-slide-in space-y-4 border-t border-ink-700 bg-ink-950/40 px-4 py-4">
          <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-xs sm:grid-cols-3">
            {[
              ['Provider', run.provider ?? '—'],
              ['Model', run.model ?? '—'],
              ['Prompt tokens', run.prompt_tokens.toLocaleString()],
              ['Completion tokens', run.completion_tokens.toLocaleString()],
              ['Total tokens', run.total_tokens.toLocaleString()],
              [
                'Estimated cost',
                formatCost(run.estimated_cost, run.estimated_cost !== null),
              ],
            ].map(([term, value]) => (
              <div key={term}>
                <dt className="text-mist-500">{term}</dt>
                <dd className="mt-0.5 font-mono text-mist-200">{value}</dd>
              </div>
            ))}
          </dl>

          {run.tool_calls.length > 0 && (
            <div>
              <h4 className="text-[11px] font-medium uppercase tracking-wider text-mist-500">
                Tools used
              </h4>
              <ul className="mt-2 space-y-1.5">
                {run.tool_calls.map((call, index) => (
                  <li key={index} className="panel-inset px-3 py-2">
                    <div className="flex items-center gap-2">
                      <code className="text-xs text-signal-400">{call.tool}</code>
                      <span
                        className={cn(
                          'rounded px-1.5 py-0.5 text-[10px] font-medium',
                          call.status === 'ok'
                            ? 'bg-verdict-500/12 text-verdict-400'
                            : call.status === 'denied'
                              ? 'bg-alarm-500/12 text-alarm-400'
                              : 'bg-caution-500/12 text-caution-500',
                        )}
                      >
                        {call.status}
                      </span>
                      <span className="ml-auto font-mono text-[10px] text-mist-500">
                        {formatDuration(call.duration_seconds)}
                      </span>
                    </div>
                    {Object.keys(call.arguments).length > 0 && (
                      <p className="mt-1.5 break-words font-mono text-[11px] text-mist-500">
                        {JSON.stringify(call.arguments)}
                      </p>
                    )}
                    {call.status === 'denied' && (
                      <p className="mt-1 text-[11px] text-alarm-400">
                        Refused by the tool allowlist — the tool was never executed.
                      </p>
                    )}
                  </li>
                ))}
              </ul>
            </div>
          )}

          {run.reasoning_summary && (
            <div>
              <h4 className="text-[11px] font-medium uppercase tracking-wider text-mist-500">
                Reasoning summary
              </h4>
              <p className="mt-1.5 text-xs leading-relaxed text-mist-300">
                {run.reasoning_summary}
              </p>
              <p className="mt-1.5 text-[10px] text-mist-500">
                A short summary written for observability. Hidden chain-of-thought is
                never requested, stored or displayed.
              </p>
            </div>
          )}

          {run.output && (
            <details>
              <summary className="cursor-pointer text-[11px] font-medium uppercase tracking-wider text-mist-500 hover:text-mist-300">
                Structured output
              </summary>
              <pre className="mt-2 max-h-72 overflow-auto rounded-md bg-ink-950 p-3 font-mono text-[11px] leading-relaxed text-mist-400">
                {JSON.stringify(run.output, null, 2)}
              </pre>
            </details>
          )}
        </div>
      )}
    </div>
  )
}
