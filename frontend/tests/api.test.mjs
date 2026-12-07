import { readFileSync } from 'node:fs'
import assert from 'node:assert/strict'
import { test } from 'node:test'
import ts from 'typescript'

const source = readFileSync(new URL('../src/api.ts', import.meta.url), 'utf8')
const { outputText } = ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2020 },
})
const api = await import('data:text/javascript;base64,' + Buffer.from(outputText).toString('base64'))
const signal = new AbortController().signal

function withFetch(handler, fn) {
  const original = globalThis.fetch
  globalThis.fetch = handler
  return Promise.resolve().then(fn).finally(() => { globalThis.fetch = original })
}
const response = (body, status = 200) => new Response(JSON.stringify(body), { status })
const hit = { doc_id: 2, acn: '1002', title: 'Engine failure', snippet: 'Engine stopped', date: '2020-01', category: null, score: 0.3, matched_terms: ['engine'] }
const result = { query: 'engine & runway', mode: 'exact', total: 1, page: 1, page_size: 20, elapsed_ms: 3, results: [hit] }

test('search sends encoded query and abort signal, preserves real result fields', () => withFetch((path, options) => {
  const url = new URL(path, 'http://localhost')
  assert.equal(url.pathname, '/api/search')
  assert.equal(url.searchParams.get('q'), result.query)
  assert.equal(url.searchParams.get('mode'), 'exact')
  assert.equal(options.signal, signal)
  return response(result)
}, async () => assert.deepEqual(await api.search(result.query, 'exact', 1, signal), result)))

test('missing search endpoint is an error, not fake results', () => withFetch(() => response({},404), async () => {
  await assert.rejects(api.search('runway', 'exact', 1, signal), /not available/)
}))

test('invalid or stale response is rejected', () => withFetch(() => response({...result, page:2}), async () => {
  await assert.rejects(api.search(result.query,'exact',1,signal), /incompatible/)
}))

test('invalid result row is rejected', () => withFetch(() => response({...result, results:[{...hit,score:'high'}]}), async () => {
  await assert.rejects(api.search(result.query,'exact',1,signal), /incompatible/)
}))

test('suggestions remain real, unique and bounded', () => withFetch(() => response({suggestions:['run','run','runway','runner','','running','runoff','rundown']}), async () => {
  assert.deepEqual(await api.suggest('run',signal), ['run','runway','runner','running','runoff'])
}))

test('detail cannot silently substitute another report', () => withFetch(() => response({doc_id:3,acn:'1003'}), async () => {
  await assert.rejects(api.detail(2,signal), /incompatible/)
}))

test('health checks response rather than merely HTTP status', () => withFetch(() => response({status:'broken'}), async () => {
  await assert.rejects(api.health(signal), /unavailable/)
}))
