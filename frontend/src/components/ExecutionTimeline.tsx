import type { AgentRun, AnalysisEvent } from '@/types'
import { cn, formatClock, formatDuration } from '@/components/primitives'

/**
 * Gantt-style view of when each agent actually ran.
 *
 * The bars are positioned from the recorded start and finish timestamps, so
 * overlapping bars mean the agents genuinely overlapped in wall-clock time.
 */
export function ExecutionTimeline({ runs }: { runs: AgentRun[] }) {
  const timed = runs.filter((run) => run.started_at && run.completed_at)
  if (timed.length === 0) {
    return <p className="py-6 text-center text-sm text-mist-500">No timing recorded yet.</p>
  }

  const starts = timed.map((run) => new Date(run.started_at!).getTime())
  const ends = timed.map((run) => new Date(run.completed_at!).getTime())
  const origin = Math.min(...starts)
  const finish = Math.max(...ends)
  const span = Math.max(finish - origin, 1)

  return (
    <div className="space-y-2">
      {timed.map((run) => {
        const start = new Date(run.started_at!).getTime()
        const end = new Date(run.completed_at!).getTime()
        const left = ((start - origin) / span) * 100
        const width = Math.max(((end - start) / span) * 100, 0.8)
        const tone =
          run.status === 'SUCCESS'
            ? 'bg-signal-500'
            : run.status === 'FAILED'
              ? 'bg-alarm-500'
              : run.status === 'TIMEOUT'
                ? 'bg-caution-500'
                : 'bg-ink-500'

        return (
          <div key={run.id} className="flex items-center gap-3">
            <span className="w-36 shrink-0 truncate text-xs text-mist-400">
              {run.display_name}
            </span>
            <div className="relative h-5 flex-1 overflow-hidden rounded bg-ink-850">
              <div
                className={cn('absolute top-0 h-full rounded', tone)}
                style={{ left: `${left}%`, width: `${width}%` }}
                title={`${formatClock(run.started_at)} → ${formatClock(run.completed_at)}`}
              />
            </div>
            <span className="w-16 shrink-0 text-right font-mono text-[11px] text-mist-400 tabular-nums">
              {formatDuration(run.duration_seconds)}
            </span>
          </div>
        )
      })}

      <div className="flex items-center gap-3 pt-1">
        <span className="w-36 shrink-0" />
        <div className="flex flex-1 justify-between font-mono text-[10px] text-mist-500">
          <span>0.00s</span>
          <span>{((finish - origin) / 1000).toFixed(2)}s</span>
        </div>
        <span className="w-16 shrink-0" />
      </div>
    </div>
  )
}

const EVENT_TONES: Record<string, string> = {
  execution_started: 'text-signal-400',
  agent_started: 'text-mist-300',
  tool_called: 'text-mist-500',
  tool_completed: 'text-mist-500',
  tool_denied: 'text-alarm-400',
  agent_retry: 'text-caution-500',
  agent_completed: 'text-verdict-400',
  agent_failed: 'text-alarm-400',
  validation_completed: 'text-signal-400',
  analysis_completed: 'text-verdict-400',
  analysis_failed: 'text-alarm-400',
}

export function ProgressLog({ events }: { events: AnalysisEvent[] }) {
  if (events.length === 0) {
    return <p className="py-6 text-center text-sm text-mist-500">Waiting for events…</p>
  }

  return (
    <ol className="max-h-96 space-y-0.5 overflow-y-auto font-mono text-[11px] leading-relaxed">
      {events.map((event) => (
        <li key={event.id} className="animate-slide-in flex gap-3">
          <span className="shrink-0 text-mist-500 tabular-nums">
            {formatClock(event.timestamp)}
          </span>
          <span className="w-40 shrink-0 truncate text-mist-500">
            {event.agent_name ? `[${event.agent_name}]` : ''}
          </span>
          <span className={cn('min-w-0 flex-1', EVENT_TONES[event.event_type] ?? 'text-mist-300')}>
            {event.message}
          </span>
        </li>
      ))}
    </ol>
  )
}
