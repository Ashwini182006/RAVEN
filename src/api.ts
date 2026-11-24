export type User = {
  id: string
  email: string
  created_at: string
  free_ai_usage_status: 'available' | 'in_progress' | 'used'
}

export type Workspace = {
  id: string
  name: string
  topic: string
  created_at: string
  updated_at: string
}

export type Paper = {
  id: string
  workspace_id: string
  filename: string
  title: string
  authors: string[]
  doi: string | null
  page_count: number | null
  file_size: number
  sha256: string
  extraction_status: 'processed' | 'no_text' | 'encrypted' | 'failed'
  analysis_status: 'not_started' | 'running' | 'completed' | 'failed'
  extraction_message: string | null
  text_truncated: boolean
  extracted_text_length: number
  text_preview: string
  uploaded_at: string
}

export type PaperDetail = Paper & { extracted_text: string }
export type PaperSummary = { total: number; analyzed: number; processed: number; no_text: number; encrypted: number; failed: number }
export type AnalysisSection = { content: string; evidence: string[] }
export type AnalysisSections = Record<'paper_title' | 'abstract_summary' | 'research_objective' | 'research_problem' | 'research_questions' | 'research_methodology' | 'methods_techniques' | 'dataset_data_sources' | 'key_findings' | 'results' | 'contributions' | 'limitations' | 'future_work' | 'technologies_models_tools' | 'keywords', AnalysisSection>
export type PaperAnalysis = { id: string; workspace_id: string; paper_id: string; paper_title: string; status: 'not_started' | 'running' | 'completed' | 'failed'; sections: AnalysisSections | null; provider: string | null; model: string | null; error: string | null; created_at: string | null; updated_at: string | null }
export type SemanticSearchResult = { segment_id: string; paper_id: string; paper_title: string; filename: string; excerpt: string; source_type: string; section: string | null; page_number: number | null; similarity: number }
export type SemanticSearchResponse = { workspace_id: string; query: string; indexed_segments: number; results: SemanticSearchResult[] }
export type SynthesisCitation = { segment_id: string; excerpt: string; paper_id: string; paper_title: string; page_number: number | null; section: string | null }
export type SynthesisSection = { content: string; citations: SynthesisCitation[] }
export type SynthesisSections = Record<'overall_research_theme' | 'common_research_objectives' | 'research_problems_addressed' | 'methodologies_across_papers' | 'techniques_and_models' | 'datasets_and_sources' | 'common_findings' | 'differences_in_results' | 'research_trends' | 'limitations_across_studies' | 'future_research_directions' | 'comparative_summary', SynthesisSection>
export type SynthesisRecord = { id: string; workspace_id: string; paper_ids: string[]; paper_titles: string[]; status: 'running' | 'completed' | 'failed'; sections: SynthesisSections | null; provider: string | null; model: string | null; error: string | null; created_at: string; updated_at: string }
export type GapCategory = 'methodological' | 'dataset' | 'research_context' | 'evaluation' | 'technology' | 'application' | 'knowledge' | 'future_research'
export type GapReference = { paper_id: string; paper_title: string; segment_id: string; excerpt: string; page_number: number | null; section: string | null; source_type: 'paper_text' | 'analysis' }
export type GapCandidate = { gap_id: string; title: string; category: GapCategory; description: string; evidence_explanation: string; why_it_matters: string; what_research_has_addressed: string; what_appears_insufficiently_addressed: string; suggested_research_direction: string; potential_research_question: string; evidence_basis: 'explicit_author_limitation' | 'explicit_author_future_work' | 'cross_paper_pattern' | 'evidence_based_inference'; evidence_strength: 'strong' | 'moderate' | 'limited'; evidence_strength_explanation: string; supporting_paper_count: number; supporting_references: GapReference[]; related_methodologies: string[]; related_datasets: string[]; related_techniques: string[]; created_at: string }
export type GapDiscoveryRecord = { id: string; workspace_id: string; paper_ids: string[]; paper_titles: string[]; status: 'running' | 'completed' | 'failed'; candidates: GapCandidate[] | null; provider: string | null; model: string | null; error: string | null; created_at: string; updated_at: string }
export type ContradictionReference = { paper_id: string; paper_title: string; segment_id: string; excerpt: string; page_number: number | null; section: string | null; source_type: 'paper_text' | 'analysis' }
export type ContradictionClaim = { claim: string; position: 'supports' | 'opposes' | 'conditional'; references: ContradictionReference[]; attribution_note: string }
export type ContradictionCandidate = { contradiction_id: string; title: string; category: 'findings_contradiction' | 'conclusion_contradiction' | 'methodological_disagreement' | 'experimental_results_disagreement' | 'dataset_dependent_disagreement' | 'context_dependent_disagreement' | 'metric_dependent_disagreement' | 'conditional_or_partial_agreement'; comparison_topic: string; description: string; claims: ContradictionClaim[]; disagreement_explanation: string; methodological_differences: string[]; dataset_differences: string[]; context_differences: string[]; metric_differences: string[]; possible_explanations: string[]; relationship: 'direct_conflict' | 'contextual_difference' | 'conditional_agreement' | 'uncertain'; relationship_note: string; evidence_strength: 'strong' | 'moderate' | 'limited'; evidence_strength_explanation: string; comparability: 'high' | 'moderate' | 'low'; comparability_explanation: string; missing_methodological_details: string[]; suggested_research_investigation: string; supporting_paper_count: number; created_at: string }
export type ContradictionDetectionRecord = { id: string; workspace_id: string; paper_ids: string[]; paper_titles: string[]; status: 'running' | 'completed' | 'failed'; notice: string | null; candidates: ContradictionCandidate[] | null; provider: string | null; model: string | null; error: string | null; created_at: string; updated_at: string }
export type ResearchIdeaReference = { paper_id: string; paper_title: string; segment_id: string; excerpt: string; page_number: number | null; section: string | null; source_type: 'paper_text' | 'analysis' }
export type ResearchIdea = { idea_id: string; title: string; category: string; short_summary: string; detailed_description: string; research_problem: string; motivation: string; evidence_based_rationale: string; opportunity_addressed: string; related_contradiction_summary: string | null; research_objectives: string[]; research_questions: string[]; proposed_methodology: {description:string;provenance:string}[]; suggested_techniques: {description:string;provenance:string}[]; dataset_requirements: {description:string;provenance:string}[]; suggested_evaluation_metrics: {description:string;provenance:string}[]; expected_contribution: string; potential_applications: string[]; implementation_complexity: string; complexity_explanation: string; resource_requirements: string[]; limitations_and_risks: string[]; feasibility_indicator: string; feasibility_explanation: string; evidence_strength: string; evidence_strength_explanation: string; assessment: {evidence_support:{score:number|null;explanation:string};gap_alignment:{score:number|null;explanation:string};research_relevance:{score:number|null;explanation:string};feasibility:{score:number|null;explanation:string};potential_contribution:{score:number|null;explanation:string};scope_clarity:{score:number|null;explanation:string};overall_score:number;overall_explanation:string}; linked_gap_ids:string[]; linked_contradiction_ids:string[]; supporting_references:ResearchIdeaReference[]; created_at:string }
export type ResearchIdeaRecord = { id:string; workspace_id:string; paper_ids:string[]; paper_titles:string[]; linked_gap_discovery_ids:string[]; linked_contradiction_detection_ids:string[]; linked_synthesis_ids:string[]; status:'running'|'completed'|'failed'; notice:string|null; ideas:ResearchIdea[]|null; provider:string|null; model:string|null; error:string|null; created_at:string; updated_at:string }
export type CodeArtifact = {path:string;name:string;file_type:'python'|'markdown'|'text'|'configuration';content:string;purpose:string;generation_status:'complete';source_reference_segment_ids:string[]}
export type CodeSynthesisRecord = {id:string;workspace_id:string;idea_generation_id:string;idea_id:string;idea_title:string;language:'python';framework:string;plan:{idea_title:string;research_problem:string;implementation_objectives:{description:string;provenance:string;source_reference_segment_ids:string[]}[];methodology:{description:string;provenance:string;source_reference_segment_ids:string[]}[];architecture_overview:string;required_modules:{name:string;path:string;purpose:string}[];required_files:string[];dependencies:string[];dataset_requirements:{description:string;provenance:string;source_reference_segment_ids:string[]}[];expected_inputs:string[];expected_outputs:string[];implementation_steps:string[];risks:string[];missing_information:string[];assumptions:string[]}|null;artifacts:CodeArtifact[]|null;validation_status:'valid'|'invalid'|null;status:'running'|'completed'|'failed';provider:string|null;model:string|null;error:string|null;notice:string|null;created_at:string;updated_at:string}
export type CodeVerificationReport = {artifact_validation:{status:string;file_count:number;total_bytes:number;issues:string[]};syntax_results:{path:string;status:'passed'|'failed';line:number|null;message:string|null}[];dependency_results:{name:string;version:string|null;status:'approved'|'unsupported'|'malformed';message:string}[];dependency_status:'approved'|'unsupported'|'malformed';verification_status:'passed'|'failed'|'incomplete';execution_status:'passed'|'failed'|'timed_out'|'rejected'|'cancelled'|'sandbox_unavailable'|'not_run';exit_code:number|null;standard_output:string;standard_error:string;output_truncated:boolean;timeout_seconds:number;timeout_occurred:boolean;resource_limit_status:'not_exceeded'|'exceeded'|'unknown';sandbox_status:'available'|'unavailable'|'not_required';sandbox_configuration:Record<string,unknown>;stages:{stage:string;status:string;message:string}[];source_references:ResearchIdeaReference[];test_results:Record<string,unknown>|null;resource_usage:Record<string,unknown>;execution_duration_ms:number|null;limitations:string[];created_at:string}
export type CodeVerificationRecord = {id:string;workspace_id:string;code_synthesis_id:string;idea_generation_id:string;idea_id:string;idea_title:string;profile:'syntax_only'|'basic_python'|'unit_tests'|'research_implementation';status:'running'|'completed'|'failed'|'incomplete';report:CodeVerificationReport|null;error:string|null;created_at:string;updated_at:string}
export type FinalReportSection = {key:string;title:string;content:string;availability:'available'|'unavailable';provenance:string;source_references:Record<string,unknown>[]}
export type FinalReport = {id:string;workspace_id:string;title:string;status:'draft'|'finalized';selected_idea_id:string|null;sections:FinalReportSection[];source_record_ids:Record<string,string[]>;paper_ids:string[];created_at:string;updated_at:string;finalized_at:string|null}
export type ResearchWorkflow = {workspace_id:string;counts:Record<string,number>;modules:{key:string;name:string;status:'completed'|'available'|'partial'|'blocked';record_count:number;last_activity:string|null;prerequisites_available:boolean;missing_prerequisites:string[];action:string}[];activity:{type:string;record_id:string;label:string;timestamp:string|null;status:string|null}[]}
export type UserSettings = {default_report_format:'markdown'|'pdf';default_verification_profile:CodeVerificationRecord['profile'];preferred_framework:string;runtime_verification_enabled:boolean;effective_runtime_verification_enabled:boolean;report_sections:string[];system:{ai_provider:string;ai_configured:boolean;embedding_provider:string;embedding_configured:boolean;sandbox_status:string;sandbox_limits:Record<string,number>;missing_prerequisites:string[]}}
export type SystemReadiness = {readiness:'ready'|'degraded'|'blocked';checked_at:string;summary:{total:number;passed:number;issues:number;blockers:number};checks:{name:string;status:'configured'|'missing'|'invalid'|'unavailable'|'not_applicable';configuration_status:string;connectivity_status:string;required:boolean;detail:string}[];limitations:string[]}

type AuthResponse = { user: User }

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message)
    this.name = 'ApiError'
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  let response: Response
  try {
    response = await fetch(`/api/v1${path}`, { ...init, headers, credentials: 'include' })
  } catch {
    throw new ApiError('RAVEN API is unreachable. Start the backend and MongoDB, then retry.', 0)
  }
  if (!response.ok) {
    let message = `Request failed (${response.status})`
    try {
      const body = await response.json() as { detail?: string | { msg?: string }[] }
      if (typeof body.detail === 'string') message = body.detail
      else if (Array.isArray(body.detail)) message = body.detail.map(issue => issue.msg || 'Invalid input').join('. ')
    } catch { /* Keep the status message when the response is not JSON. */ }
    throw new ApiError(message, response.status)
  }
  if (response.status === 204) return undefined as T
  const result = await response.json() as T
  if (/^\/workspaces\/[^/]+\/(papers\/[^/]+\/analysis|syntheses|gap-discoveries|contradiction-detections|research-ideas|code-syntheses)$/.test(path)) {
    window.dispatchEvent(new Event('raven-ai-usage-updated'))
  }
  return result
}

function upload<T>(workspaceId: string, file: File, onProgress: (percent: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest()
    xhr.open('POST', `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/papers`)
    xhr.withCredentials = true
    xhr.upload.onprogress = event => { if (event.lengthComputable) onProgress(Math.round(event.loaded * 100 / event.total)) }
    xhr.onerror = () => reject(new ApiError('RAVEN API is unreachable. Start the backend and MongoDB, then retry.', 0))
    xhr.onload = () => {
      if (xhr.status >= 200 && xhr.status < 300) {
        try { resolve(JSON.parse(xhr.responseText) as T) } catch { reject(new ApiError('The upload response could not be read.', xhr.status)) }
        return
      }
      let message = `Upload failed (${xhr.status})`
      try {
        const body = JSON.parse(xhr.responseText) as { detail?: string | { msg?: string }[] }
        if (typeof body.detail === 'string') message = body.detail
        else if (Array.isArray(body.detail)) message = body.detail.map(issue => issue.msg || 'Invalid upload').join('. ')
      } catch { /* Keep the status message for non-JSON failures. */ }
      reject(new ApiError(message, xhr.status))
    }
    const form = new FormData()
    form.append('file', file, file.name)
    xhr.send(form)
  })
}

export const ravenApi = {
  me: () => request<User>('/auth/me'),
  register: async (email: string, password: string) => (await request<AuthResponse>('/auth/register', { method: 'POST', body: JSON.stringify({ email, password }) })).user,
  login: async (email: string, password: string) => (await request<AuthResponse>('/auth/login', { method: 'POST', body: JSON.stringify({ email, password }) })).user,
  logout: () => request<void>('/auth/logout', { method: 'POST' }),
  listWorkspaces: () => request<Workspace[]>('/workspaces'),
  createWorkspace: (name: string, topic: string) => request<Workspace>('/workspaces', { method: 'POST', body: JSON.stringify({ name, topic }) }),
  updateWorkspace: (id: string, name: string, topic: string) => request<Workspace>(`/workspaces/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify({ name, topic }) }),
  deleteWorkspace: (id: string) => request<void>(`/workspaces/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  paperSummary: () => request<PaperSummary>('/papers/summary'),
  workspacePapers: (workspaceId: string, limit = 100, skip = 0) => request<Paper[]>(`/workspaces/${encodeURIComponent(workspaceId)}/papers?limit=${limit}&skip=${skip}`),
  paperDetails: (workspaceId: string, paperId: string) => request<PaperDetail>(`/workspaces/${encodeURIComponent(workspaceId)}/papers/${encodeURIComponent(paperId)}`),
  uploadPaper: (workspaceId: string, file: File, onProgress: (percent: number) => void) => upload<Paper>(workspaceId, file, onProgress),
  deletePaper: (workspaceId: string, paperId: string) => request<void>(`/workspaces/${encodeURIComponent(workspaceId)}/papers/${encodeURIComponent(paperId)}`, { method: 'DELETE' }),
  paperAnalysis: (workspaceId: string, paperId: string) => request<PaperAnalysis>(`/workspaces/${encodeURIComponent(workspaceId)}/papers/${encodeURIComponent(paperId)}/analysis`),
  paperAnalysisStatus: (workspaceId: string, paperId: string) => request<PaperAnalysis>(`/workspaces/${encodeURIComponent(workspaceId)}/papers/${encodeURIComponent(paperId)}/analysis/status`),
  analyzePaper: (workspaceId: string, paperId: string, rerun = false) => request<PaperAnalysis>(`/workspaces/${encodeURIComponent(workspaceId)}/papers/${encodeURIComponent(paperId)}/analysis`, { method: 'POST', body: JSON.stringify({ rerun }) }),
  semanticSearch: (workspaceId: string, query: string, limit = 20) => request<SemanticSearchResponse>(`/workspaces/${encodeURIComponent(workspaceId)}/semantic-search`, { method: 'POST', body: JSON.stringify({ query, limit }) }),
  listSyntheses: (workspaceId: string) => request<SynthesisRecord[]>(`/workspaces/${encodeURIComponent(workspaceId)}/syntheses`),
  getSynthesis: (workspaceId: string, synthesisId: string) => request<SynthesisRecord>(`/workspaces/${encodeURIComponent(workspaceId)}/syntheses/${encodeURIComponent(synthesisId)}`),
  createSynthesis: (workspaceId: string, paperIds?: string[], rerun = false) => request<SynthesisRecord>(`/workspaces/${encodeURIComponent(workspaceId)}/syntheses`, { method: 'POST', body: JSON.stringify({ paper_ids: paperIds ?? null, rerun }) }),
  listGapDiscoveries: (workspaceId: string) => request<GapDiscoveryRecord[]>(`/workspaces/${encodeURIComponent(workspaceId)}/gap-discoveries`),
  getGapDiscovery: (workspaceId: string, discoveryId: string) => request<GapDiscoveryRecord>(`/workspaces/${encodeURIComponent(workspaceId)}/gap-discoveries/${encodeURIComponent(discoveryId)}`),
  createGapDiscovery: (workspaceId: string, paperIds?: string[], rerun = false) => request<GapDiscoveryRecord>(`/workspaces/${encodeURIComponent(workspaceId)}/gap-discoveries`, { method: 'POST', body: JSON.stringify({ paper_ids: paperIds ?? null, rerun }) }),
  listContradictionDetections: (workspaceId: string) => request<ContradictionDetectionRecord[]>(`/workspaces/${encodeURIComponent(workspaceId)}/contradiction-detections`),
  getContradictionDetection: (workspaceId: string, detectionId: string) => request<ContradictionDetectionRecord>(`/workspaces/${encodeURIComponent(workspaceId)}/contradiction-detections/${encodeURIComponent(detectionId)}`),
  createContradictionDetection: (workspaceId: string, paperIds?: string[], rerun = false) => request<ContradictionDetectionRecord>(`/workspaces/${encodeURIComponent(workspaceId)}/contradiction-detections`, { method: 'POST', body: JSON.stringify({ paper_ids: paperIds ?? null, rerun }) }),
  listResearchIdeas: (workspaceId: string) => request<ResearchIdeaRecord[]>(`/workspaces/${encodeURIComponent(workspaceId)}/research-ideas`),
  getResearchIdeaRun: (workspaceId: string, runId: string) => request<ResearchIdeaRecord>(`/workspaces/${encodeURIComponent(workspaceId)}/research-ideas/${encodeURIComponent(runId)}`),
  createResearchIdeas: (workspaceId: string, paperIds?: string[], rerun = false) => request<ResearchIdeaRecord>(`/workspaces/${encodeURIComponent(workspaceId)}/research-ideas`, {method:'POST',body:JSON.stringify({paper_ids:paperIds??null,rerun})}),
  listCodeSyntheses: (workspaceId:string) => request<CodeSynthesisRecord[]>(`/workspaces/${encodeURIComponent(workspaceId)}/code-syntheses`),
  getCodeSynthesis: (workspaceId:string,synthesisId:string) => request<CodeSynthesisRecord>(`/workspaces/${encodeURIComponent(workspaceId)}/code-syntheses/${encodeURIComponent(synthesisId)}`),
  createCodeSynthesis: (workspaceId:string,ideaGenerationId:string,ideaId:string,framework:string,scope:string,instructions:string,rerun=false) => request<CodeSynthesisRecord>(`/workspaces/${encodeURIComponent(workspaceId)}/code-syntheses`,{method:'POST',body:JSON.stringify({idea_generation_id:ideaGenerationId,idea_id:ideaId,language:'python',framework,implementation_scope:scope,instructions,rerun})}),
  listCodeVerifications: (workspaceId:string) => request<CodeVerificationRecord[]>(`/workspaces/${encodeURIComponent(workspaceId)}/code-verifications`),
  getCodeVerification: (workspaceId:string,verificationId:string) => request<CodeVerificationRecord>(`/workspaces/${encodeURIComponent(workspaceId)}/code-verifications/${encodeURIComponent(verificationId)}`),
  verifyCodeSynthesis: (workspaceId:string,synthesisId:string,profile:CodeVerificationRecord['profile']) => request<CodeVerificationRecord>(`/workspaces/${encodeURIComponent(workspaceId)}/code-syntheses/${encodeURIComponent(synthesisId)}/verify`,{method:'POST',body:JSON.stringify({profile})}),
  researchWorkflow: (workspaceId:string) => request<ResearchWorkflow>(`/workspaces/${encodeURIComponent(workspaceId)}/research-workflow`),
  listFinalReports: (workspaceId:string) => request<FinalReport[]>(`/workspaces/${encodeURIComponent(workspaceId)}/final-reports`),
  getFinalReport: (workspaceId:string,reportId:string) => request<FinalReport>(`/workspaces/${encodeURIComponent(workspaceId)}/final-reports/${encodeURIComponent(reportId)}`),
  createFinalReport: (workspaceId:string,ideaGenerationId?:string,ideaId?:string) => request<FinalReport>(`/workspaces/${encodeURIComponent(workspaceId)}/final-reports`,{method:'POST',body:JSON.stringify({idea_generation_id:ideaGenerationId??null,idea_id:ideaId??null})}),
  finalizeFinalReport: (workspaceId:string,reportId:string) => request<FinalReport>(`/workspaces/${encodeURIComponent(workspaceId)}/final-reports/${encodeURIComponent(reportId)}/finalize`,{method:'POST'}),
  exportFinalReportUrl: (workspaceId:string,reportId:string,format:'markdown'|'pdf') => `/api/v1/workspaces/${encodeURIComponent(workspaceId)}/final-reports/${encodeURIComponent(reportId)}/export?format=${format}`,
  getSettings: () => request<UserSettings>('/settings'),
  saveSettings: (settings:Omit<UserSettings,'effective_runtime_verification_enabled'|'system'>) => request<UserSettings>('/settings',{method:'PUT',body:JSON.stringify(settings)}),
  systemReadiness: () => request<SystemReadiness>('/system/readiness'),
}
