import { useEffect, useState } from 'react'
import { Link, useNavigate } from 'react-router-dom'
import { api, ApiError } from '@/services/api'
import type { DocumentSummary } from '@/types'
import { AGENT_DESCRIPTIONS, AGENT_LABELS, AGENT_ORDER } from '@/types'
import { EmptyState, ErrorNotice, Panel, Spinner, cn } from '@/components/primitives'

const EXAMPLE = 'Change the study inclusion age range from 18-65 years to 18-75 years.'

const OTHER_EXAMPLES = [
  'Add a new secondary endpoint measuring fasting plasma glucose at Week 18.',
  'Remove the Week 18 visit from the schedule of assessments.',
  'Change the primary endpoint assessment window from Week 24 to Week 26.',
]

export function NewAnalysisPage() {
  const navigate = useNavigate()
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [description, setDescription] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    api
      .listDocuments()
      .then((data) => setDocuments(data.documents.filter((d) => d.status === 'INDEXED')))
      .catch(() => setDocuments([]))
      .finally(() => setLoading(false))
  }, [])

  const toggle = (id: string) => {
    setSelected((previous) => {
      const next = new Set(previous)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const submit = async () => {
    setSubmitting(true)
    setError(null)
    try {
      const analysis = await api.createAnalysis(description, Array.from(selected))
      navigate(`/analyses/${analysis.id}`)
    } catch (cause) {
      setError(cause instanceof ApiError ? cause.message : 'Could not start the analysis')
      setSubmitting(false)
    }
  }

  const tooShort = description.trim().length < 10

  return (
    <div className="space-y-7">
      <header>
        <h1 className="text-xl font-semibold tracking-tight text-mist-100">New Analysis</h1>
        <p className="mt-1 text-sm text-mist-500">
          Describe a proposed documentation or process change. The agents will trace its
          impact through the indexed documents and produce an evidence-linked report.
        </p>
      </header>

      {loading ? (
        <Spinner label="Loading documents…" />
      ) : documents.length === 0 ? (
        <EmptyState
          title="No indexed documents"
          description="An analysis needs at least one indexed document to retrieve evidence from."
          action={
            <Link
              to="/documents"
              className="rounded-md bg-signal-500 px-3.5 py-2 text-sm font-medium text-white hover:bg-signal-600"
            >
              Upload a document
            </Link>
          }
        />
      ) : (
        <div className="grid gap-6 lg:grid-cols-3">
          <div className="space-y-6 lg:col-span-2">
            <Panel title="Proposed change">
              <textarea
                value={description}
                onChange={(event) => setDescription(event.target.value)}
                rows={6}
                placeholder={`Describe the proposed clinical trial change…\n\ne.g. ${EXAMPLE}`}
                className="w-full resize-y rounded-lg border border-ink-600 bg-ink-950 px-4 py-3 text-sm text-mist-100 placeholder:text-mist-500/70 focus:border-signal-500 focus:outline-none"
              />
              <div className="mt-3 flex flex-wrap items-center gap-2">
                <span className="text-xs text-mist-500">Try:</span>
                {[EXAMPLE, ...OTHER_EXAMPLES].map((example) => (
                  <button
                    key={example}
                    onClick={() => setDescription(example)}
                    className="rounded border border-ink-600 px-2 py-1 text-[11px] text-mist-400 hover:border-signal-500/50 hover:text-mist-200"
                  >
                    {example.length > 46 ? `${example.slice(0, 46)}…` : example}
                  </button>
                ))}
              </div>

              <div className="mt-5 flex items-center justify-between">
                <p className="text-xs text-mist-500">
                  {selected.size === 0
                    ? `Searching all ${documents.length} indexed documents`
                    : `Scoped to ${selected.size} document${selected.size === 1 ? '' : 's'}`}
                </p>
                <button
                  onClick={submit}
                  disabled={tooShort || submitting}
                  className={cn(
                    'rounded-md px-4 py-2 text-sm font-medium transition-colors',
                    tooShort || submitting
                      ? 'cursor-not-allowed bg-ink-700 text-mist-500'
                      : 'bg-signal-500 text-white hover:bg-signal-600',
                  )}
                >
                  {submitting ? 'Starting…' : 'Analyze Change'}
                </button>
              </div>

              {error && (
                <div className="mt-4">
                  <ErrorNotice message={error} />
                </div>
              )}
            </Panel>

            <Panel
              title="Document scope"
              subtitle="Leave everything unchecked to search all indexed documents"
            >
              <ul className="space-y-2">
                {documents.map((document) => (
                  <li key={document.id}>
                    <label
                      className={cn(
                        'flex cursor-pointer items-center gap-3 rounded-lg border px-3.5 py-2.5 transition-colors',
                        selected.has(document.id)
                          ? 'border-signal-500/50 bg-signal-500/8'
                          : 'border-ink-700 hover:border-ink-600 hover:bg-ink-850',
                      )}
                    >
                      <input
                        type="checkbox"
                        checked={selected.has(document.id)}
                        onChange={() => toggle(document.id)}
                        className="h-4 w-4 rounded border-ink-500 bg-ink-800 accent-signal-500"
                      />
                      <span className="min-w-0 flex-1">
                        <span className="block truncate text-sm text-mist-200">
                          {document.filename}
                        </span>
                        <span className="block text-[11px] text-mist-500">
                          {document.chunk_count} chunks ·{' '}
                          {document.page_count != null
                            ? `${document.page_count} pages`
                            : 'no page numbers'}
                        </span>
                      </span>
                    </label>
                  </li>
                ))}
              </ul>
            </Panel>
          </div>

          <Panel title="Agent workflow" className="h-fit">
            <ol className="space-y-2.5">
              {AGENT_ORDER.map((agent, index) => (
                <li key={agent} className="flex gap-3">
                  <div className="flex flex-col items-center">
                    <span className="flex h-6 w-6 items-center justify-center rounded-full border border-ink-600 bg-ink-800 font-mono text-[11px] text-mist-400">
                      {index + 1}
                    </span>
                    {index < AGENT_ORDER.length - 1 && (
                      <span className="mt-1 h-full w-px flex-1 bg-ink-700" />
                    )}
                  </div>
                  <div className="pb-2.5">
                    <p className="text-sm font-medium text-mist-200">
                      {AGENT_LABELS[agent]}
                    </p>
                    <p className="mt-0.5 text-xs text-mist-500">
                      {AGENT_DESCRIPTIONS[agent]}
                    </p>
                    {index === 1 && (
                      <p className="mt-1 text-[11px] text-signal-400">
                        Runs concurrently with the next two
                      </p>
                    )}
                  </div>
                </li>
              ))}
            </ol>
          </Panel>
        </div>
      )}
    </div>
  )
}
