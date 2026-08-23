// Small shared presentational pieces used across pages.

import type { ReactNode } from 'react'
import type {
  AgentStatus,
  AnalysisStatus,
  Classification,
  ImpactLevel,
  ValidationStatus,
} from '@/types'

export function cn(...parts: Array<string | false | null | undefined>): string {
  return parts.filter(Boolean).join(' ')
}

// ------------------------------------------------------------------ badges
const IMPACT_STYLES: Record<ImpactLevel, string> = {
  LOW: 'bg-verdict-500/12 text-verdict-400 border-verdict-500/30',
  MEDIUM: 'bg-caution-500/12 text-caution-500 border-caution-500/30',
  HIGH: 'bg-alarm-500/12 text-alarm-400 border-alarm-500/30',
  CRITICAL: 'bg-severe-500/15 text-severe-500 border-severe-500/40',
}

export function ImpactBadge({ level, large }: { level: ImpactLevel; large?: boolean }) {
  return (
    <span
      className={cn(
        'inline-flex items-center rounded-md border font-semibold tracking-wide',
        large ? 'px-3 py-1.5 text-sm' : 'px-2 py-0.5 text-xs',
        IMPACT_STYLES[level],
      )}
    >
      {level}
    </span>
  )
}

const CLASSIFICATION_STYLES: Record<Classification, string> = {
  CONFIRMED: 'bg-verdict-500/12 text-verdict-400 border-verdict-500/30',
  INFERRED: 'bg-signal-500/12 text-signal-400 border-signal-500/30',
  UNCERTAIN: 'bg-ink-700 text-mist-400 border-ink-600',
}

export function ClassificationBadge({ value }: { value: Classification }) {
  return (
    <span
      className={cn(
        'inline-flex items-center rounded border px-2 py-0.5 text-[11px] font-semibold tracking-wide',
        CLASSIFICATION_STYLES[value],
      )}
    >
      {value}
    </span>
  )
}

const VALIDATION_STYLES: Record<ValidationStatus, string> = {
  VALIDATED: 'bg-verdict-500/12 text-verdict-400 border-verdict-500/30',
  PARTIALLY_VALIDATED: 'bg-caution-500/12 text-caution-500 border-caution-500/30',
  UNSUPPORTED: 'bg-alarm-500/12 text-alarm-400 border-alarm-500/30',
}

export function ValidationBadge({ value }: { value: ValidationStatus }) {
  return (
    <span
      className={cn(
        'inline-flex items-center rounded border px-2 py-0.5 text-[11px] font-medium',
        VALIDATION_STYLES[value],
      )}
    >
      {value.replace(/_/g, ' ')}
    </span>
  )
}

const AGENT_STATUS_STYLES: Record<AgentStatus, string> = {
  PENDING: 'bg-ink-700 text-mist-500 border-ink-600',
  RUNNING: 'bg-signal-500/15 text-signal-400 border-signal-500/40',
  SUCCESS: 'bg-verdict-500/12 text-verdict-400 border-verdict-500/30',
  FAILED: 'bg-alarm-500/12 text-alarm-400 border-alarm-500/30',
  TIMEOUT: 'bg-caution-500/12 text-caution-500 border-caution-500/30',
  SKIPPED: 'bg-ink-700 text-mist-500 border-ink-600',
}

export function AgentStatusBadge({ status }: { status: AgentStatus }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-semibold',
        AGENT_STATUS_STYLES[status],
      )}
    >
      {status === 'RUNNING' && (
        <span className="h-1.5 w-1.5 rounded-full bg-signal-400 animate-pulse-ring" />
      )}
      {status}
    </span>
  )
}

const ANALYSIS_STATUS_STYLES: Record<AnalysisStatus, string> = {
  PENDING: 'bg-ink-700 text-mist-400 border-ink-600',
  RUNNING: 'bg-signal-500/15 text-signal-400 border-signal-500/40',
  COMPLETED: 'bg-verdict-500/12 text-verdict-400 border-verdict-500/30',
  DEGRADED: 'bg-caution-500/12 text-caution-500 border-caution-500/30',
  FAILED: 'bg-alarm-500/12 text-alarm-400 border-alarm-500/30',
}

export function AnalysisStatusBadge({ status }: { status: AnalysisStatus }) {
  return (
    <span
      className={cn(
        'inline-flex items-center gap-1.5 rounded border px-2 py-0.5 text-[11px] font-semibold',
        ANALYSIS_STATUS_STYLES[status],
      )}
    >
      {status === 'RUNNING' && (
        <span className="h-1.5 w-1.5 rounded-full bg-signal-400 animate-pulse-ring" />
      )}
      {status}
    </span>
  )
}

export function SeverityDot({ severity }: { severity: string | null }) {
  const colour =
    severity === 'CRITICAL'
      ? 'bg-severe-500'
      : severity === 'HIGH'
        ? 'bg-alarm-500'
        : severity === 'MEDIUM'
          ? 'bg-caution-500'
          : 'bg-verdict-500'
  return <span className={cn('inline-block h-2 w-2 rounded-full', colour)} />
}

// ------------------------------------------------------------------- layout
export function Panel({
  title,
  subtitle,
  actions,
  children,
  className,
}: {
  title?: string
  subtitle?: string
  actions?: ReactNode
  children: ReactNode
  className?: string
}) {
  return (
    <section className={cn('panel', className)}>
      {(title || actions) && (
        <header className="flex items-start justify-between gap-4 border-b border-ink-700 px-5 py-3.5">
          <div>
            {title && (
              <h2 className="text-sm font-semibold tracking-wide text-mist-100">{title}</h2>
            )}
            {subtitle && <p className="mt-0.5 text-xs text-mist-500">{subtitle}</p>}
          </div>
          {actions}
        </header>
      )}
      <div className="p-5">{children}</div>
    </section>
  )
}

export function StatCard({
  label,
  value,
  hint,
  tone = 'neutral',
}: {
  label: string
  value: string
  hint?: string
  tone?: 'neutral' | 'good' | 'warn' | 'bad'
}) {
  const toneClass =
    tone === 'good'
      ? 'text-verdict-400'
      : tone === 'warn'
        ? 'text-caution-500'
        : tone === 'bad'
          ? 'text-alarm-400'
          : 'text-mist-100'
  return (
    <div className="panel px-5 py-4">
      <p className="text-[11px] font-medium uppercase tracking-wider text-mist-500">{label}</p>
      <p className={cn('mt-2 text-2xl font-semibold tabular-nums', toneClass)}>{value}</p>
      {hint && <p className="mt-1 text-xs text-mist-500">{hint}</p>}
    </div>
  )
}

export function MetricBar({ label, value }: { label: string; value: number }) {
  const percent = Math.round(Math.min(1, Math.max(0, value)) * 100)
  const tone =
    percent >= 80 ? 'bg-verdict-500' : percent >= 50 ? 'bg-caution-500' : 'bg-alarm-500'
  return (
    <div>
      <div className="flex items-baseline justify-between text-xs">
        <span className="text-mist-400">{label}</span>
        <span className="font-mono font-medium text-mist-200 tabular-nums">{percent}%</span>
      </div>
      <div className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-ink-700">
        <div className={cn('h-full rounded-full', tone)} style={{ width: `${percent}%` }} />
      </div>
    </div>
  )
}

export function EmptyState({
  title,
  description,
  action,
}: {
  title: string
  description: string
  action?: ReactNode
}) {
  return (
    <div className="flex flex-col items-center justify-center rounded-lg border border-dashed border-ink-600 px-6 py-14 text-center">
      <h3 className="text-sm font-medium text-mist-200">{title}</h3>
      <p className="mt-1.5 max-w-md text-sm text-mist-500">{description}</p>
      {action && <div className="mt-5">{action}</div>}
    </div>
  )
}

export function Spinner({ label }: { label?: string }) {
  return (
    <div className="flex items-center gap-2.5 text-sm text-mist-400">
      <span className="h-3.5 w-3.5 animate-spin rounded-full border-2 border-ink-600 border-t-signal-500" />
      {label}
    </div>
  )
}

export function ErrorNotice({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex items-start justify-between gap-4 rounded-lg border border-alarm-500/30 bg-alarm-500/8 px-4 py-3">
      <p className="text-sm text-alarm-400">{message}</p>
      {onRetry && (
        <button
          onClick={onRetry}
          className="shrink-0 rounded border border-alarm-500/40 px-2.5 py-1 text-xs text-alarm-400 hover:bg-alarm-500/12"
        >
          Retry
        </button>
      )}
    </div>
  )
}

// ------------------------------------------------------------------ helpers
export function formatDuration(seconds: number | null | undefined): string {
  if (seconds == null) return '—'
  if (seconds < 1) return `${Math.round(seconds * 1000)}ms`
  if (seconds < 60) return `${seconds.toFixed(2)}s`
  const minutes = Math.floor(seconds / 60)
  return `${minutes}m ${Math.round(seconds % 60)}s`
}

export function formatTokens(tokens: number | null | undefined): string {
  if (tokens == null) return '—'
  if (tokens < 1000) return String(tokens)
  return `${(tokens / 1000).toFixed(1)}k`
}

/** Cost is only ever rendered when the backend actually knows the pricing. */
export function formatCost(
  cost: number | null | undefined,
  available = true,
): string {
  if (!available || cost == null) return 'Cost unavailable'
  if (cost === 0) return '$0.00'
  if (cost < 0.01) return `$${cost.toFixed(5)}`
  return `$${cost.toFixed(4)}`
}

export function formatPercent(value: number | null | undefined): string {
  if (value == null) return '—'
  return `${Math.round(value * 100)}%`
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return '—'
  return new Date(iso).toLocaleString(undefined, {
    dateStyle: 'medium',
    timeStyle: 'short',
  })
}

export function formatClock(iso: string | null | undefined): string {
  if (!iso) return '--:--:--'
  const date = new Date(iso)
  return `${date.toLocaleTimeString(undefined, { hour12: false })}.${String(
    date.getMilliseconds(),
  ).padStart(3, '0')}`
}

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`
}
