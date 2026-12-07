/** Transport contract proposed in issue #11; no synthetic data fallback. */
export type Mode = 'exact' | 'semantic'
export type Hit = {
  doc_id: number; acn: string; title: string; snippet: string
  date: string | null; category: string | null; score: number; matched_terms: string[]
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
    finite(v.score) && stringList(v.matched_terms)
}

async function json(path: string, signal: AbortSignal): Promise<unknown> {
  const response = await fetch(path, { signal, headers: { Accept: 'application/json' } })
  if (!response.ok) {
    if (response.status === 404 || response.status === 503) throw new Error('This service is not available yet.')
    if (response.status === 422 || response.status === 400) throw new Error('The request was not accepted. Check your input.')
    if (response.status === 429) throw new Error('Too many requests. Please try again shortly.')
    throw new Error('The service could not complete your request.')
  }
  return response.json()
}

export async function health(signal: AbortSignal): Promise<void> {
  const v = await json('/api/health', signal)
  if (!object(v) || v.status !== 'ok') throw new Error('API health unavailable.')
}

export async function search(query: string, mode: Mode, page: number, signal: AbortSignal): Promise<SearchResponse> {
  const params = new URLSearchParams({ q: query, mode, page: String(page), page_size: '20' })
  const v = await json('/api/search?' + params, signal)
  if (!object(v) || v.query !== query || v.mode !== mode ||
      !integer(v.total) || v.page !== page || v.page_size !== 20 ||
      !finite(v.elapsed_ms) || !Array.isArray(v.results) || !v.results.every(isHit) ||
      v.results.length > 20 || v.results.length > v.total) {
    throw new Error('Search returned an incompatible response.')
  }
  return { query, mode, page, total: v.total, page_size: 20, elapsed_ms: v.elapsed_ms, results: v.results }
}

export async function suggest(prefix: string, signal: AbortSignal): Promise<string[]> {
  const v = await json('/api/suggest?' + new URLSearchParams({ prefix, limit: '5' }), signal)
  if (!object(v) || !stringList(v.suggestions)) throw new Error('Suggestions unavailable.')
  return [...new Set(v.suggestions.filter(s => s.trim() && s.length <= 80))].slice(0, 5)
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
