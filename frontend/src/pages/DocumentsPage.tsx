import { useCallback, useEffect, useRef, useState } from 'react'
import { api, ApiError } from '@/services/api'
import type { AppConfig, DocumentSummary } from '@/types'
import {
  EmptyState,
  ErrorNotice,
  Panel,
  Spinner,
  cn,
  formatBytes,
  formatDateTime,
} from '@/components/primitives'

interface UploadOutcome {
  filename: string
  ok: boolean
  message: string
}

export function DocumentsPage({ config }: { config: AppConfig | null }) {
  const [documents, setDocuments] = useState<DocumentSummary[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [uploading, setUploading] = useState(false)
  const [outcomes, setOutcomes] = useState<UploadOutcome[]>([])
  const [dragging, setDragging] = useState(false)
  const inputRef = useRef<HTMLInputElement>(null)

  const load = useCallback(() => {
    setLoading(true)
    api
      .listDocuments()
      .then((data) => {
        setDocuments(data.documents)
        setError(null)
      })
      .catch((cause) =>
        setError(cause instanceof Error ? cause.message : 'Could not load documents'),
      )
      .finally(() => setLoading(false))
  }, [])

  useEffect(load, [load])

  const upload = useCallback(
    async (files: FileList | File[]) => {
      const list = Array.from(files)
      if (list.length === 0) return
      setUploading(true)
      const results: UploadOutcome[] = []

      for (const file of list) {
        try {
          const response = await api.uploadDocument(file)
          results.push({
            filename: file.name,
            ok: true,
            message:
              `Indexed ${response.chunk_count} chunks` +
              (response.duplicate_of ? ' (identical content already uploaded)' : ''),
          })
        } catch (cause) {
          results.push({
            filename: file.name,
            ok: false,
            message:
              cause instanceof ApiError ? cause.message : 'Upload failed unexpectedly',
          })
        }
      }

      setOutcomes(results)
      setUploading(false)
      load()
    },
    [load],
  )

  const accept = config?.supported_file_types.join(',') ?? '.pdf,.docx,.txt,.md'

  return (
    <div className="space-y-7">
      <header>
        <h1 className="text-xl font-semibold tracking-tight text-mist-100">Documents</h1>
        <p className="mt-1 text-sm text-mist-500">
          Uploaded documents are extracted, split into section-aware chunks, embedded
          and indexed for retrieval. Only PDFs carry real page numbers; other formats
          show “Page unavailable” rather than an invented one.
        </p>
      </header>

      <Panel title="Upload">
        <div
          onDragOver={(event) => {
            event.preventDefault()
            setDragging(true)
          }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => {
            event.preventDefault()
            setDragging(false)
            void upload(event.dataTransfer.files)
          }}
          onClick={() => inputRef.current?.click()}
          className={cn(
            'flex cursor-pointer flex-col items-center justify-center rounded-lg border-2 border-dashed px-6 py-10 transition-colors',
            dragging
              ? 'border-signal-500 bg-signal-500/8'
              : 'border-ink-600 hover:border-ink-500 hover:bg-ink-850',
          )}
        >
          <input
            ref={inputRef}
            type="file"
            multiple
            accept={accept}
            className="hidden"
            onChange={(event) => {
              if (event.target.files) void upload(event.target.files)
              event.target.value = ''
            }}
          />
          {uploading ? (
            <Spinner label="Extracting, chunking, embedding…" />
          ) : (
            <>
              <p className="text-sm text-mist-200">
                Drop files here, or click to choose
              </p>
              <p className="mt-1.5 text-xs text-mist-500">
                {accept.replace(/\./g, '').toUpperCase().split(',').join(' · ')}
                {config && ` · up to ${config.max_upload_size_mb} MB each`}
              </p>
            </>
          )}
        </div>

        {outcomes.length > 0 && (
          <ul className="mt-4 space-y-2">
            {outcomes.map((outcome) => (
              <li
                key={outcome.filename}
                className={cn(
                  'flex items-start gap-2.5 rounded-md border px-3 py-2 text-xs',
                  outcome.ok
                    ? 'border-verdict-500/25 bg-verdict-500/8 text-verdict-400'
                    : 'border-alarm-500/25 bg-alarm-500/8 text-alarm-400',
                )}
              >
                <span className="font-mono">{outcome.ok ? '✓' : '✕'}</span>
                <span>
                  <span className="font-medium">{outcome.filename}</span> —{' '}
                  {outcome.message}
                </span>
              </li>
            ))}
          </ul>
        )}
      </Panel>

      {error && <ErrorNotice message={error} onRetry={load} />}

      <Panel
        title="Indexed documents"
        subtitle={`${documents.length} document${documents.length === 1 ? '' : 's'}`}
      >
        {loading && documents.length === 0 ? (
          <Spinner label="Loading documents…" />
        ) : documents.length === 0 ? (
          <EmptyState
            title="No documents yet"
            description="Upload a protocol, statistical analysis plan or CRF specification. Sample synthetic documents are in data/sample."
          />
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-ink-700 text-left text-[11px] uppercase tracking-wider text-mist-500">
                  <th className="pb-2.5 pr-4 font-medium">Document</th>
                  <th className="pb-2.5 pr-4 font-medium">Type</th>
                  <th className="pb-2.5 pr-4 font-medium">Pages</th>
                  <th className="pb-2.5 pr-4 font-medium">Chunks</th>
                  <th className="pb-2.5 pr-4 font-medium">Uploaded</th>
                  <th className="pb-2.5 pr-4 font-medium">Indexed</th>
                  <th className="pb-2.5 font-medium" />
                </tr>
              </thead>
              <tbody className="divide-y divide-ink-800">
                {documents.map((document) => (
                  <tr key={document.id} className="hover:bg-ink-850">
                    <td className="py-3 pr-4">
                      <p className="font-medium text-mist-200">{document.filename}</p>
                      <p className="mt-0.5 font-mono text-[11px] text-mist-500">
                        {formatBytes(document.file_size_bytes)} · sha256{' '}
                        {document.file_hash.slice(0, 12)}…
                      </p>
                      {document.sections.length > 0 && (
                        <p className="mt-1 text-[11px] text-mist-500">
                          {document.sections.length} sections detected
                        </p>
                      )}
                    </td>
                    <td className="py-3 pr-4">
                      <span className="rounded bg-ink-700 px-1.5 py-0.5 font-mono text-[11px] uppercase text-mist-300">
                        {document.document_type}
                      </span>
                    </td>
                    <td className="py-3 pr-4 text-mist-400">
                      {document.page_count ?? (
                        <span
                          className="text-mist-500"
                          title="This format carries no page information"
                        >
                          n/a
                        </span>
                      )}
                    </td>
                    <td className="py-3 pr-4 font-mono text-mist-300 tabular-nums">
                      {document.chunk_count}
                    </td>
                    <td className="py-3 pr-4 text-xs text-mist-500">
                      {formatDateTime(document.upload_timestamp)}
                    </td>
                    <td className="py-3 pr-4">
                      <span
                        className={cn(
                          'rounded border px-2 py-0.5 text-[11px] font-medium',
                          document.status === 'INDEXED'
                            ? 'border-verdict-500/30 bg-verdict-500/10 text-verdict-400'
                            : document.status === 'FAILED'
                              ? 'border-alarm-500/30 bg-alarm-500/10 text-alarm-400'
                              : 'border-ink-600 bg-ink-700 text-mist-400',
                        )}
                      >
                        {document.status}
                      </span>
                      {document.error && (
                        <p className="mt-1 max-w-xs text-[11px] text-alarm-400">
                          {document.error}
                        </p>
                      )}
                    </td>
                    <td className="py-3 text-right">
                      <button
                        onClick={async () => {
                          await api.deleteDocument(document.id)
                          load()
                        }}
                        className="rounded px-2 py-1 text-xs text-mist-500 hover:bg-alarm-500/10 hover:text-alarm-400"
                      >
                        Delete
                      </button>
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
