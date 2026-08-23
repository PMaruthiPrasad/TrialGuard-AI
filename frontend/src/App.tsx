import { useEffect, useState } from 'react'
import { NavLink, Navigate, Route, Routes } from 'react-router-dom'
import { api } from '@/services/api'
import type { AppConfig } from '@/types'
import { cn } from '@/components/primitives'
import { OverviewPage } from '@/pages/OverviewPage'
import { DocumentsPage } from '@/pages/DocumentsPage'
import { NewAnalysisPage } from '@/pages/NewAnalysisPage'
import { AnalysesPage } from '@/pages/AnalysesPage'
import { AnalysisExecutionPage } from '@/pages/AnalysisExecutionPage'
import { ReportPage } from '@/pages/ReportPage'

const NAV = [
  { to: '/overview', label: 'Overview' },
  { to: '/documents', label: 'Documents' },
  { to: '/new', label: 'New Analysis' },
  { to: '/analyses', label: 'Analyses' },
]

function ProviderChip({ config }: { config: AppConfig | null }) {
  if (!config) {
    return <span className="text-xs text-mist-500">connecting…</span>
  }
  const isMock = config.active_provider === 'mock'
  return (
    <div className="flex items-center gap-2">
      <span
        className={cn(
          'inline-flex items-center gap-1.5 rounded border px-2 py-1 text-[11px] font-medium',
          isMock
            ? 'border-caution-500/30 bg-caution-500/10 text-caution-500'
            : 'border-verdict-500/30 bg-verdict-500/10 text-verdict-400',
        )}
        title={
          config.fell_back_to_mock
            ? `${config.requested_provider} is not configured, so the mock provider is being used`
            : `Provider: ${config.active_provider}`
        }
      >
        <span className="h-1.5 w-1.5 rounded-full bg-current" />
        {config.active_provider}
      </span>
      <span className="hidden font-mono text-[11px] text-mist-500 sm:inline">
        {config.active_model}
      </span>
    </div>
  )
}

export default function App() {
  const [config, setConfig] = useState<AppConfig | null>(null)

  useEffect(() => {
    api.config().then(setConfig).catch(() => setConfig(null))
  }, [])

  return (
    <div className="min-h-screen bg-ink-950">
      <header className="sticky top-0 z-30 border-b border-ink-700 bg-ink-900/85 backdrop-blur">
        <div className="mx-auto flex h-14 max-w-[1400px] items-center gap-6 px-6">
          <NavLink to="/overview" className="flex items-center gap-2.5">
            <ShieldMark />
            <span className="text-[15px] font-semibold tracking-tight text-mist-100">
              TrialGuard <span className="text-signal-500">AI</span>
            </span>
          </NavLink>

          <nav className="flex items-center gap-1">
            {NAV.map((item) => (
              <NavLink
                key={item.to}
                to={item.to}
                className={({ isActive }) =>
                  cn(
                    'rounded-md px-3 py-1.5 text-sm transition-colors',
                    isActive
                      ? 'bg-ink-700 text-mist-100'
                      : 'text-mist-400 hover:bg-ink-800 hover:text-mist-200',
                  )
                }
              >
                {item.label}
              </NavLink>
            ))}
          </nav>

          <div className="ml-auto">
            <ProviderChip config={config} />
          </div>
        </div>
      </header>

      <main className="mx-auto max-w-[1400px] px-6 py-7">
        <Routes>
          <Route path="/" element={<Navigate to="/overview" replace />} />
          <Route path="/overview" element={<OverviewPage />} />
          <Route path="/documents" element={<DocumentsPage config={config} />} />
          <Route path="/new" element={<NewAnalysisPage />} />
          <Route path="/analyses" element={<AnalysesPage />} />
          <Route path="/analyses/:id" element={<AnalysisExecutionPage />} />
          <Route path="/analyses/:id/report" element={<ReportPage />} />
          <Route path="*" element={<Navigate to="/overview" replace />} />
        </Routes>
      </main>

      <footer className="border-t border-ink-800 px-6 py-5">
        <p className="mx-auto max-w-[1400px] text-xs text-mist-500">
          Engineering and documentation impact analysis only. TrialGuard AI does not
          provide medical advice, clinical recommendations, or patient-specific
          determinations. Sample documents are synthetic and not for clinical use.
        </p>
      </footer>
    </div>
  )
}

function ShieldMark() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
      <path
        d="M12 2.5 4.5 5.5v6c0 4.6 3.2 8.9 7.5 10 4.3-1.1 7.5-5.4 7.5-10v-6L12 2.5Z"
        stroke="currentColor"
        strokeWidth="1.6"
        className="text-signal-500"
        strokeLinejoin="round"
      />
      <path
        d="m8.8 12 2.3 2.3 4.1-4.6"
        stroke="currentColor"
        strokeWidth="1.8"
        className="text-verdict-400"
        strokeLinecap="round"
        strokeLinejoin="round"
      />
    </svg>
  )
}
