/** Transport contract proposed in issue #11; no synthetic data fallback. */
export type Mode = 'exact' | 'semantic'
export type Hit = {
  doc_id: number; acn: string; title: string; snippet: string
  date: string | null; category: string | null; score: number; matched_terms: string[]; expanded_terms?: string[]
}
export type SearchResponse = {
  query: string; mode: Mode; total: number; page: number; page_size: number
  elapsed_ms: number; results: Hit[]
}
export type Detail = {
  doc_id: number; acn: string; synopsis?: string; narrative_1?: string
  narrative_2?: string; callback_1?: string; callback_2?: string
  metadata?: Record<string, unknown>
}

const object = (v: unknown): v is Record<string, unknown> =>
  typeof v === 'object' && v !== null && !Array.isArray(v)
const integer = (v: unknown): v is number => typeof v === 'number' && Number.isSafeInteger(v) && v >= 0
const finite = (v: unknown): v is number => typeof v === 'number' && Number.isFinite(v) && v >= 0
const text = (v: unknown): v is string => typeof v === 'string'
const optionalText = (v: unknown): boolean => v === null || text(v)
const stringList = (v: unknown): v is string[] => Array.isArray(v) && v.every(text)

function isHit(v: unknown): v is Hit {
  return object(v) && integer(v.doc_id) && text(v.acn) && text(v.title) &&
    text(v.snippet) && optionalText(v.date) && optionalText(v.category) &&
    finite(v.score) && stringList(v.matched_terms) &&
    v.matched_terms.length <= 32 && v.matched_terms.every(t => t.length > 0 && t.length <= 512) &&
    (v.expanded_terms === undefined || (stringList(v.expanded_terms) && v.expanded_terms.length <= 10 && v.expanded_terms.every(t => t.length > 0 && t.length <= 512)))
}

// Per-request bounds cover the response body, not just response headers.
const MAX_JSON_BYTES = 4 * 1024 * 1024
const REQUEST_TIMEOUT_MS = 15000

export class ApiError extends Error {
  constructor(message: string, readonly status: number | null = null) {
    super(message)
    this.name = 'ApiError'
  }
}

async function json(path: string, signal: AbortSignal, init: RequestInit = {}): Promise<unknown> {
  const controller = new AbortController()
  const abort = () => controller.abort()
  signal.addEventListener('abort', abort, {once:true})
  if (signal.aborted) abort()
  let timedOut = false
  const timeout = setTimeout(() => { timedOut = true; controller.abort() }, REQUEST_TIMEOUT_MS)
  let reader: ReadableStreamDefaultReader<Uint8Array> | undefined
  try {
    const response = await fetch(path, {
      ...init, signal: controller.signal, redirect:'error',
      cache:'no-store', credentials:'same-origin',
      headers: { Accept: 'application/json', ...init.headers }
    })
    if (!response.ok) {
      const status = response.status
      const message = status === 404 || status === 503 ? 'This service is not available yet.'
        : status === 422 || status === 400 ? 'The request was not accepted. Check your input.'
        : status === 413 ? 'The report exceeds the server upload limit.'
        : status === 401 || status === 403 ? 'You are not authorized to perform this operation.'
        : status === 409 ? 'The request conflicts with existing data.'
        : status === 429 ? 'Too many requests. Please try again shortly.'
        : 'The service could not complete your request.'
      // Do not consume arbitrary upstream error HTML or expose internal messages.
      void response.body?.cancel().catch(() => {})
      throw new ApiError(message,status)
    }
    if (!/^application\/(?:json|[a-z0-9.+-]+\+json)(?:\s*;|$)/i.test(response.headers.get('content-type') ?? '')) {
      void response.body?.cancel().catch(() => {})
      throw new ApiError('The service returned a non-JSON response.')
    }
    const declared = response.headers.get('content-length')
    if (declared !== null && Number(declared) > MAX_JSON_BYTES) {
      void response.body?.cancel().catch(() => {})
      throw new ApiError('The service response exceeded the size limit.')
    }
    reader = response.body?.getReader()
    if (!reader) throw new ApiError('The service returned an empty response.')
    const decoder = new TextDecoder('utf-8',{fatal:true})
    let size = 0
    let body = ''
    while (true) {
      const {done,value} = await reader.read()
      if (done) break
      size += value.byteLength
      if (size > MAX_JSON_BYTES) throw new ApiError('The service response exceeded the size limit.')
      body += decoder.decode(value,{stream:true})
    }
    body += decoder.decode()
    try { return JSON.parse(body) }
    catch { throw new ApiError('The service returned invalid JSON.') }
  } catch (err) {
    if (timedOut) throw new ApiError('The request timed out. Please check the connection.')
    if (signal.aborted) throw new DOMException('Request cancelled','AbortError')
    if (err instanceof ApiError) throw err
    throw new ApiError('The service could not be reached or returned unreadable data.')
  } finally {
    if (reader) { void reader.cancel().catch(() => {}); reader.releaseLock() }
    clearTimeout(timeout)
    signal.removeEventListener('abort',abort)
  }
}

export async function health(signal: AbortSignal): Promise<'ready'|'not-ready'|'connected'> {
  const v = await json('/api/health', signal)
  if (!object(v) || v.status !== 'ok' || (v.index_ready !== undefined && typeof v.index_ready !== 'boolean')) throw new Error('API health unavailable.')
  return v.index_ready === true ? 'ready' : v.index_ready === false ? 'not-ready' : 'connected'
}

export async function search(query: string, mode: Mode, page: number, signal: AbortSignal): Promise<SearchResponse> {
  const params = new URLSearchParams({ q: query, mode, page: String(page), page_size: '20' })
  const v = await json('/api/search?' + params, signal)
  if (!object(v) || v.query !== query || v.mode !== mode ||
      !integer(v.total) || v.page !== page || v.page_size !== 20 ||
      !finite(v.elapsed_ms) || !Array.isArray(v.results) || !v.results.every(isHit) ||
      v.results.length !== Math.max(0, Math.min(20, v.total - (page - 1) * 20)) ||
      new Set(v.results.map(row => row.doc_id)).size !== v.results.length) {
    throw new Error('Search returned an incompatible response.')
  }
  return { query, mode, page, total: v.total, page_size: 20, elapsed_ms: v.elapsed_ms, results: v.results }
}

export async function suggest(prefix: string, signal: AbortSignal): Promise<string[]> {
  const v = await json('/api/suggest?' + new URLSearchParams({ prefix, limit: '5' }), signal)
  if (!object(v) || !stringList(v.suggestions)) throw new Error('Suggestions unavailable.')
  return [...new Set(v.suggestions.filter(s => s.trim() && s.length <= 80 && s.toLowerCase().startsWith(prefix.toLowerCase())))].slice(0, 5)
}

export async function detail(id: number, signal: AbortSignal): Promise<Detail> {
  const v = await json('/api/documents/' + id, signal)
  if (!object(v) || v.doc_id !== id || !text(v.acn)) throw new Error('Report returned an incompatible response.')
  const result: Detail = { doc_id: id, acn: v.acn }
  for (const field of ['synopsis', 'narrative_1', 'narrative_2', 'callback_1', 'callback_2'] as const) {
    if (text(v[field])) result[field] = v[field]
  }
  if (object(v.metadata)) result.metadata = v.metadata
  return result
}

export type ManualReport = { synopsis: string; narrative: string; date: string | null; category: string | null }
export type Job = { job_id: string; status: 'queued' | 'running' | 'succeeded' | 'failed'; doc_id?: number; error?: string }
export const MAX_UPLOAD_BYTES = 1024 * 1024
export type SubmissionMode = 'local' | 'read-only' | 'code'
export async function submissionMode(signal: AbortSignal): Promise<SubmissionMode> {
  const value = await json('/api/submission/access', signal)
  if (!object(value) || (value.mode !== 'local' && value.mode !== 'read-only' && value.mode !== 'code')) throw new Error('Submission access unavailable.')
  return value.mode
}
export async function unlockSubmission(code: string, signal: AbortSignal): Promise<{token:string; expires_in:number}> {
  const value = await json('/api/submission/unlock',signal,{method:'POST',headers:{'X-Submission-Code':code}})
  if (!object(value) || !text(value.token) || !/^[A-Za-z0-9_.-]{1,256}$/.test(value.token) ||
      !integer(value.expires_in) || value.expires_in < 1 || value.expires_in > 1800) throw new Error('Invalid access response.')
  return {token:value.token, expires_in:value.expires_in}
}
const auth = (token?:string): Record<string,string> => token ? {Authorization:'Bearer '+token} : {}

function decodeJob(v: unknown, expectedId?: string): Job {
  if (!object(v) || !text(v.job_id) || !/^[a-zA-Z0-9_-]{1,128}$/.test(v.job_id) ||
      (expectedId !== undefined && v.job_id !== expectedId) ||
      (v.status !== 'queued' && v.status !== 'running' && v.status !== 'succeeded' && v.status !== 'failed') ||
      (v.status === 'succeeded' && !integer(v.doc_id))) {
    throw new Error('Indexing returned an incompatible job response. Do not resubmit until the original request is checked.')
  }
  return { job_id: v.job_id, status: v.status,
    ...(integer(v.doc_id) ? {doc_id: v.doc_id} : {}),
    ...(text(v.error) ? {error: v.error.slice(0,500)} : {}) }
}

export async function submitManual(report: ManualReport, signal: AbortSignal, token?: string): Promise<Job> {
  return decodeJob(await json('/api/documents', signal, {
    method: 'POST', headers: {'Content-Type':'application/json',...auth(token)}, body: JSON.stringify(report)
  }))
}

export async function uploadReport(file: File, signal: AbortSignal, token?: string): Promise<Job> {
  if (!/\.(json|txt)$/i.test(file.name) || !file.size || file.size > MAX_UPLOAD_BYTES) {
    throw new Error('Choose a nonempty JSON or TXT file no larger than 1 MiB.')
  }
  const form = new FormData()
  form.append('file', file)
  return decodeJob(await json('/api/documents/upload', signal, {method:'POST',body:form,headers:auth(token)}))
}

export async function getJob(id: string, signal: AbortSignal, token?: string): Promise<Job> {
  if (!/^[a-zA-Z0-9_-]{1,128}$/.test(id)) throw new Error('Invalid job identifier.')
  return decodeJob(await json('/api/jobs/' + encodeURIComponent(id),signal,{headers:auth(token)}),id)
}
