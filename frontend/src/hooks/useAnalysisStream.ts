import { useCallback, useEffect, useRef, useState } from 'react'
import { api } from '@/services/api'
import type { AnalysisDetail, AnalysisEvent } from '@/types'

const TERMINAL_EVENTS = new Set(['analysis_completed', 'analysis_failed'])

interface StreamState {
  events: AnalysisEvent[]
  detail: AnalysisDetail | null
  connected: boolean
  finished: boolean
  error: string | null
  loading: boolean
}

/**
 * Subscribes to the analysis event stream.
 *
 * The events are the orchestrator's real events, pushed over SSE as they happen -
 * the backend replays anything already recorded on connect, then keeps the socket
 * open. When the run reaches a terminal event the full detail is fetched once.
 */
export function useAnalysisStream(analysisId: string | undefined): StreamState & {
  refresh: () => void
} {
  const [events, setEvents] = useState<AnalysisEvent[]>([])
  const [detail, setDetail] = useState<AnalysisDetail | null>(null)
  const [connected, setConnected] = useState(false)
  const [finished, setFinished] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const seenRef = useRef<Set<number>>(new Set())

  const fetchDetail = useCallback(async () => {
    if (!analysisId) return
    try {
      const data = await api.getAnalysis(analysisId)
      setDetail(data)
      if (['COMPLETED', 'DEGRADED', 'FAILED'].includes(data.status)) {
        setFinished(true)
      }
    } catch (cause) {
      setError(cause instanceof Error ? cause.message : 'Could not load the analysis')
    } finally {
      setLoading(false)
    }
  }, [analysisId])

  useEffect(() => {
    if (!analysisId) return

    seenRef.current = new Set()
    setEvents([])
    setDetail(null)
    setFinished(false)
    setError(null)
    setLoading(true)

    void fetchDetail()

    const source = new EventSource(api.streamUrl(analysisId))
    let closed = false

    const close = () => {
      if (!closed) {
        closed = true
        source.close()
        setConnected(false)
      }
    }

    source.onopen = () => setConnected(true)

    const handleEvent = (raw: MessageEvent) => {
      let payload: AnalysisEvent
      try {
        payload = JSON.parse(raw.data)
      } catch {
        return
      }
      if (typeof payload.sequence !== 'number') return
      if (seenRef.current.has(payload.sequence)) return
      seenRef.current.add(payload.sequence)

      setEvents((previous) =>
        [...previous, payload].sort((a, b) => a.sequence - b.sequence),
      )

      // Refresh the detail as agents finish so their cards fill in live.
      if (
        payload.event_type === 'agent_completed' ||
        payload.event_type === 'agent_failed' ||
        payload.event_type === 'validation_completed'
      ) {
        void fetchDetail()
      }
      if (TERMINAL_EVENTS.has(payload.event_type)) {
        setFinished(true)
        void fetchDetail()
        close()
      }
    }

    // The backend names each SSE event after its type, so subscribe per type
    // as well as to the default channel.
    const namedEvents = [
      'execution_started',
      'agent_started',
      'tool_called',
      'tool_completed',
      'tool_denied',
      'agent_retry',
      'agent_completed',
      'agent_failed',
      'validation_completed',
      'analysis_completed',
      'analysis_failed',
    ]
    for (const name of namedEvents) {
      source.addEventListener(name, handleEvent as EventListener)
    }
    source.addEventListener('stream_closed', () => close())
    source.onmessage = handleEvent

    source.onerror = () => {
      // EventSource retries on its own; only give up once the run has finished.
      setConnected(false)
      if (finished) close()
    }

    return () => close()
    // `finished` intentionally excluded: including it would restart the stream.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [analysisId, fetchDetail])

  return { events, detail, connected, finished, error, loading, refresh: fetchDetail }
}
