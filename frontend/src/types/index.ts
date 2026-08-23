// Shapes returned by the backend API. These mirror the Pydantic response models
// in backend/app/schemas/api.py.

export type AnalysisStatus =
  | 'PENDING'
  | 'RUNNING'
  | 'COMPLETED'
  | 'DEGRADED'
  | 'FAILED'

export type AgentStatus =
  | 'PENDING'
  | 'RUNNING'
  | 'SUCCESS'
  | 'FAILED'
  | 'TIMEOUT'
  | 'SKIPPED'

export type ImpactLevel = 'LOW' | 'MEDIUM' | 'HIGH' | 'CRITICAL'
export type Severity = ImpactLevel
export type Classification = 'CONFIRMED' | 'INFERRED' | 'UNCERTAIN'
export type ValidationStatus =
  | 'VALIDATED'
  | 'PARTIALLY_VALIDATED'
  | 'UNSUPPORTED'

export interface ProviderStatus {
  requested_provider: string
  active_provider: string
  active_model: string
  fell_back_to_mock: boolean
  availability: Record<string, boolean>
  embedding_provider: string
  embedding_dim: number
}

export interface AppConfig extends ProviderStatus {
  max_upload_size_mb: number
  supported_file_types: string[]
}

export interface HealthResponse {
  status: string
  app_env: string
  database: string
  database_reachable: boolean
  provider: ProviderStatus
  version: string
}

export interface DocumentSummary {
  id: string
  filename: string
  document_type: string
  page_count: number | null
  chunk_count: number
  status: string
  file_hash: string
  file_size_bytes: number
  upload_timestamp: string
  indexed_at: string | null
  error: string | null
  sections: string[]
  warnings: string[]
}

export interface UploadResponse {
  document: DocumentSummary
  chunk_count: number
  warnings: string[]
  duplicate_of: string | null
}

export interface Evidence {
  id: string
  chunk_id: string | null
  document_id: string | null
  document_name: string
  page_number: number | null
  page_display: string
  section: string | null
  quoted_text: string
  relevance_score: number | null
  resolved: boolean
}

export interface Finding {
  id: string
  source_agent: string
  category: string
  severity: Severity | null
  finding: string
  rationale: string | null
  evidence_ids: string[]
  confidence: number | null
  classification: Classification
  original_classification: Classification | null
  validation_status: ValidationStatus | null
  validation_notes: string[]
}

export interface ToolCall {
  tool: string
  arguments: Record<string, unknown>
  status: string
  duration_seconds: number
  result_summary: string
}

export interface AgentRun {
  id: string
  agent_name: string
  display_name: string
  status: AgentStatus
  started_at: string | null
  completed_at: string | null
  duration_seconds: number | null
  provider: string | null
  model: string | null
  prompt_tokens: number
  completion_tokens: number
  total_tokens: number
  estimated_cost: number | null
  confidence: number | null
  retries: number
  error: string | null
  tool_calls: ToolCall[]
  reasoning_summary: string | null
  output: Record<string, unknown> | null
}

export interface AnalysisEvent {
  id: string
  sequence: number
  timestamp: string
  event_type: string
  agent_name: string | null
  message: string
  data: Record<string, unknown>
}

export interface PlannerOutput {
  change_type: string
  change_summary: string
  investigation_questions: string[]
  required_evidence: string[]
  likely_affected_areas: string[]
  agents_required: string[]
  reasoning_summary: string
  confidence: number
}

export interface ImpactMapNode {
  area: string
  children: string[]
}

export interface FinalReport {
  executive_summary: string
  overall_impact: ImpactLevel
  affected_areas: string[]
  impact_map: ImpactMapNode[]
  affected_requirements: string[]
  risk_assessment: string[]
  recommended_validation_tests: string[]
  documentation_impact: string[]
  engineering_actions: string[]
  confirmed_points: string[]
  inferred_points: string[]
  uncertain_points: string[]
  evidence_sufficiency: string
  reasoning_summary: string
  confidence: number
}

export interface CheckResult {
  check: string
  passed: boolean
  detail: string
}

export interface FindingValidation {
  finding_id: string
  source_agent: string
  finding: string
  status: ValidationStatus
  original_classification: Classification
  final_classification: Classification
  downgraded: boolean
  cited_evidence_ids: string[]
  resolved_evidence_ids: string[]
  unresolved_evidence_ids: string[]
  checks: CheckResult[]
  notes: string[]
}

export interface ValidationReport {
  findings: FindingValidation[]
  total_findings: number
  validated_finding_count: number
  partially_validated_count: number
  unsupported_claim_count: number
  downgraded_count: number
  total_citations: number
  resolved_citations: number
  unresolved_citations: number
  grounding_score: number
  citation_coverage: number
  evidence_validation_rate: number
  no_findings: boolean
  summary: string
  key_gaps: string[]
}

export interface AnalysisMetrics {
  grounding_score?: number
  citation_coverage?: number
  evidence_validation_rate?: number
  unsupported_claim_count?: number
  validated_finding_count?: number
  downgraded_finding_count?: number
  total_findings?: number
  no_findings?: boolean
  agent_success_rate?: number
  agents_total?: number
  agents_succeeded?: number
  agents_failed?: number
  tool_call_count?: number
  tool_denied_count?: number
  retry_count?: number
  total_duration_seconds?: number
  sequential_estimate_seconds?: number
  parallel_time_saved_seconds?: number
  prompt_tokens?: number
  completion_tokens?: number
  total_tokens?: number
  estimated_cost?: number | null
  cost_available?: boolean
  evidence_items?: number
  resolved_evidence_items?: number
  notes?: string[]
}

export interface AnalysisSummary {
  id: string
  created_at: string
  completed_at: string | null
  change_description: string
  status: AnalysisStatus
  overall_impact: ImpactLevel | null
  grounding_score: number | null
  confidence: number | null
  provider: string | null
  model: string | null
  total_tokens: number
  estimated_cost: number | null
  cost_available: boolean
  duration_seconds: number | null
  document_ids: string[]
  error: string | null
}

export interface AnalysisDetail extends AnalysisSummary {
  prompt_tokens: number
  completion_tokens: number
  sequential_estimate_seconds: number | null
  plan: PlannerOutput | null
  report: FinalReport | null
  metrics: AnalysisMetrics
  validation: ValidationReport | null
  agent_runs: AgentRun[]
  findings: Finding[]
  evidence: Evidence[]
}

export interface ReportResponse {
  analysis_id: string
  status: AnalysisStatus
  change_description: string
  generated_at: string | null
  overall_impact: ImpactLevel | null
  grounding_score: number | null
  confidence: number | null
  report: FinalReport | null
  findings: Finding[]
  evidence: Evidence[]
  validation: ValidationReport | null
  metrics: AnalysisMetrics
  disclaimer: string
}

export interface Overview {
  total_documents: number
  indexed_documents: number
  total_analyses: number
  completed_analyses: number
  average_grounding_score: number | null
  average_agent_success_rate: number | null
  total_tokens: number
  total_estimated_cost: number | null
}

// The six agents, in the order the orchestrator runs them.
export const AGENT_ORDER = [
  'planner',
  'document_evidence',
  'impact_analyst',
  'risk_analyst',
  'evidence_validator',
  'final_reviewer',
] as const

export const AGENT_LABELS: Record<string, string> = {
  planner: 'Planner',
  document_evidence: 'Evidence Agent',
  impact_analyst: 'Impact Analyst',
  risk_analyst: 'Risk Analyst',
  evidence_validator: 'Evidence Validator',
  final_reviewer: 'Final Reviewer',
}

export const AGENT_DESCRIPTIONS: Record<string, string> = {
  planner: 'Turns the change into a structured investigation plan',
  document_evidence: 'Retrieves supporting passages from the documents',
  impact_analyst: 'Traces downstream consequences of the change',
  risk_analyst: 'Identifies process and compliance exposure',
  evidence_validator: 'Checks every citation resolves — in Python',
  final_reviewer: 'Synthesises the validated findings into the report',
}
