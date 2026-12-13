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
const response = (body, status = 200) => new Response(JSON.stringify(body), { status, headers: {'Content-Type':'application/json'} })
const hit = { doc_id: 2, acn: '1002', title: 'Engine failure', snippet: 'Engine stopped', date: '2020-01', category: null, score: 0.3, matched_terms: ['engine'] }
const result = { query: 'engine & runway', mode: 'exact', total: 1, page: 1, page_size: 20, elapsed_ms: 3, results: [hit] }

test('search sends encoded query and abort signal, preserves real result fields', () => withFetch((path, options) => {
  const url = new URL(path, 'http://localhost')
  assert.equal(url.pathname, '/api/search')
  assert.equal(url.searchParams.get('q'), result.query)
  assert.equal(url.searchParams.get('mode'), 'exact')
  assert.equal(options.signal.aborted, false)
  assert.equal(options.redirect, 'error')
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
  assert.equal(options.signal.aborted,false)
  return response({job_id:'job-1',status:'succeeded',doc_id:42})
}, async () => assert.deepEqual(await api.getJob('job-1',signal),{job_id:'job-1',status:'succeeded',doc_id:42})))

test('rejects non-JSON and invalid JSON responses', async () => {
  await withFetch(() => new Response('<html>proxy</html>'), async () => {
    await assert.rejects(api.health(signal), /non-JSON/)
  })
  await withFetch(() => new Response('{broken', {headers:{'Content-Type':'application/json'}}), async () => {
    await assert.rejects(api.health(signal), /invalid JSON/)
  })
})

test('rejects oversized streamed JSON even without Content-Length', () => withFetch(() => new Response(
  new ReadableStream({start(controller) {
    controller.enqueue(new Uint8Array(4*1024*1024+1))
    controller.close()
  }}), {headers:{'Content-Type':'application/json'}}
), async () => {
  await assert.rejects(api.health(signal), /size limit/)
}))

test('caller cancellation propagates to the underlying fetch', async () => {
  const caller = new AbortController()
  await withFetch((path,options) => new Promise((resolve,reject) => {
    options.signal.addEventListener('abort', () => reject(new DOMException('cancelled','AbortError')), {once:true})
  }), async () => {
    const pending = api.health(caller.signal)
    caller.abort()
    await assert.rejects(pending, {name:'AbortError'})
  })
})

test('stalled request times out and aborts transport', async t => {
  t.mock.timers.enable({apis:['setTimeout']})
  await withFetch((path,options) => new Promise((resolve,reject) => {
    options.signal.addEventListener('abort', () => reject(new DOMException('cancelled','AbortError')), {once:true})
  }), async () => {
    const pending = api.health(signal)
    t.mock.timers.tick(15000)
    await assert.rejects(pending, /timed out/)
  })
})

test('rejects duplicate document IDs and incomplete result pages', async () => {
  for (const invalid of [{...result,total:2,results:[hit,hit]}, {...result,total:2}]) {
    await withFetch(() => response(invalid), async () => {
      await assert.rejects(api.search(result.query,'exact',1,signal), /incompatible/)
    })
  }
})

test('suggestions must match the typed prefix', () => withFetch(() => response({suggestions:['weather','Runway','run','engine']}), async () => {
  assert.deepEqual(await api.suggest('run',signal),['Runway','run'])
}))

test('server error response exposes controlled status but not raw internals', () => withFetch(() => response({detail:'internal secret'},413), async () => {
  await assert.rejects(api.uploadReport(new File(['x'],'report.txt'),signal), err =>
    err instanceof api.ApiError && err.status===413 && /upload limit/.test(err.message) && !err.message.includes('secret'))
}))

test('health distinguishes index readiness from connectivity', async () => {
  for(const [body,expected] of [[{status:'ok',index_ready:true},'ready'],[{status:'ok',index_ready:false},'not-ready'],[{status:'ok'},'connected']]){
    await withFetch(()=>response(body),async()=>assert.equal(await api.health(signal),expected))
  }
  await withFetch(()=>response({status:'ok',index_ready:'yes'}),async()=>assert.rejects(api.health(signal),/unavailable/))
})

test('semantic result expansions are preserved and bounded', async () => {
  const semantic={...result,mode:'semantic',results:[{...hit,expanded_terms:['motor']}]}
  await withFetch(()=>response(semantic),async()=>assert.deepEqual(await api.search(result.query,'semantic',1,signal),semantic))
  await withFetch(()=>response({...semantic,results:[{...hit,expanded_terms:[42]}]}),async()=>assert.rejects(api.search(result.query,'semantic',1,signal),/incompatible/))
})
