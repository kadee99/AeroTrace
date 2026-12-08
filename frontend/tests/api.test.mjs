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

test('manual submission uses the proposed JSON contract and never invents a receipt', () => withFetch((path, options) => {
  assert.equal(path,'/api/documents')
  assert.equal(options.method,'POST')
  assert.equal(options.headers['Content-Type'],'application/json')
  assert.equal(JSON.parse(options.body).narrative,'Test narrative')
  return response({job_id:'job-1',status:'queued'},202)
}, async () => assert.deepEqual(await api.submitManual({synopsis:'Test',narrative:'Test narrative',date:null,category:null},signal),{job_id:'job-1',status:'queued'})))

test('upload uses multipart without manually setting a boundary', () => withFetch((path, options) => {
  assert.equal(path,'/api/documents/upload')
  assert.equal(options.method,'POST')
  assert.equal(options.headers['Content-Type'],undefined)
  assert.equal(options.body.get('file').name,'report.txt')
  return response({job_id:'job-2',status:'queued'},202)
}, async () => assert.equal((await api.uploadReport(new File(['report'],'report.txt'),signal)).job_id,'job-2')))

test('invalid uploads are rejected before any request', () => withFetch(() => { throw Error('unexpected request') }, async () => {
  for (const file of [new File(['x'],'report.exe'),new File([],'empty.json'),new File([new Uint8Array(1048577)],'large.txt')]) {
    await assert.rejects(api.uploadReport(file,signal),/JSON or TXT/)
  }
}))

test('job success must include the committed document ID', () => withFetch(() => response({job_id:'job-1',status:'succeeded'}), async () => {
  await assert.rejects(api.getJob('job-1',signal),/incompatible job/)
}))

test('job polling rejects a mismatched receipt', () => withFetch(() => response({job_id:'other',status:'running'}), async () => {
  await assert.rejects(api.getJob('job-1',signal),/incompatible job/)
}))

test('job status preserves server-confirmed success', () => withFetch((path,options) => {
  assert.equal(path,'/api/jobs/job-1')
  assert.equal(options.signal,signal)
  return response({job_id:'job-1',status:'succeeded',doc_id:42})
}, async () => assert.deepEqual(await api.getJob('job-1',signal),{job_id:'job-1',status:'succeeded',doc_id:42})))
