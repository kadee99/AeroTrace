// Actual HTTP browser test: no Playwright API interception or fake UI results.
// All data and vectors are generated test fixtures, not full-corpus evidence.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import { setTimeout as sleep } from 'node:timers/promises'
import { fileURLToPath } from 'node:url'
import { chromium } from 'playwright'

const backend = fileURLToPath(new URL('../../backend/', import.meta.url))
const base = 'http://127.0.0.1:4179'
const api = spawn(process.env.PYTHON || 'python', ['-m','scripts.browser_fixture'], {cwd:backend,stdio:'inherit'})
let server, browser
async function waitFor(check, child) {
  for(let i=0;i<120;i++){
    if(child.exitCode !== null) throw Error('Test server exited: '+child.exitCode)
    try { if(await check()) return } catch {}
    await sleep(250)
  }
  throw Error('Test server readiness deadline exceeded')
}
async function stop(child) {
  if (!child || child.exitCode !== null || child.signalCode !== null) return
  const done = once(child,'exit')
  child.kill()
  await done
}
try {
  await waitFor(async()=> (await (await fetch('http://127.0.0.1:8000/api/health')).json()).index_ready===true, api)
  server=spawn(process.execPath,['node_modules/vite/bin/vite.js','preview','--host','127.0.0.1','--port','4179','--strictPort'],{stdio:'inherit'})
  await waitFor(async()=> (await fetch(base)).ok,server)
  browser=await chromium.launch({channel:'chrome',headless:true})
  const page=await browser.newPage({viewport:{width:1440,height:900},reducedMotion:'reduce'})
  const errors=[]
  page.on('pageerror',error=>errors.push(String(error)))
  await page.goto(base)
  await page.getByRole('button',{name:'Archive ready'}).waitFor()
  const input=page.getByRole('combobox')
  async function search(q,mode,count) {
    await page.getByRole('button',{name:mode,exact:true}).click()
    await input.fill(q)
    await page.getByRole('button',{name:'Search',exact:true}).click()
    await page.getByRole('heading',{name:count+' matching reports',exact:true}).waitFor()
  }
  await input.fill('engine and run')
  await page.getByRole('option',{name:'runway',exact:true}).waitFor()
  await input.press('ArrowDown')
  await input.press('Enter')
  assert.equal(await input.inputValue(),'engine and runway ')
  await input.press('Enter')
  await page.getByRole('heading',{name:'1 matching reports',exact:true}).waitFor()
  await page.getByRole('button',{name:'Engine and runway',exact:true}).click()
  await page.getByText('A pilot reported engine and runway concerns.',{exact:true}).waitFor()
  await page.getByRole('button',{name:'Close',exact:true}).click()
  await search('motor','Exact',1)
  assert.equal(await page.locator('.hit').count(),1)
  await search('motor','Semantic',3)
  assert.equal(await page.locator('.hit').count(),3)
  assert.ok(await page.getByText('Related: engine',{exact:true}).count()>=1)
  await search('runway','Exact',25)
  assert.equal(await page.locator('.hit').count(),20)
  const pageOne=await page.locator('.hit-meta').allTextContents()
  await page.getByRole('button',{name:'Next',exact:true}).click()
  await page.getByText('Page 2 of 2',{exact:true}).waitFor()
  assert.equal(await page.locator('.hit').count(),5)
  const pageTwo=await page.locator('.hit-meta').allTextContents()
  assert.ok(pageTwo.every(item=>!pageOne.includes(item)))
  await search('unfindablefixtureword','Exact',0)
  await page.getByRole('heading',{name:'No matching reports'}).waitFor()
  await page.setViewportSize({width:390,height:844})
  await page.getByRole('button',{name:'Add report'}).click()
  const modal=page.getByRole('dialog',{name:'Add a report.'})
  await modal.getByLabel('Synopsis').fill('Zebratrace observation')
  await modal.getByLabel('Narrative').fill('Synthetic test report containing zebratrace and runway.')
  await modal.getByRole('button',{name:'Submit for indexing'}).click()
  await modal.getByText('Indexed successfully',{exact:true}).waitFor()
  await modal.getByRole('button',{name:'Add another report'}).click()
  await modal.getByRole('button',{name:'JSON / TXT file'}).click()
  await modal.locator('input[type=file]').setInputFiles({name:'fixture.txt',mimeType:'text/plain',buffer:Buffer.from('Foxtrace note. Synthetic report about runway.')})
  await modal.getByRole('button',{name:'Submit for indexing'}).click()
  await modal.getByText('Indexed successfully',{exact:true}).waitFor()
  await modal.getByRole('button',{name:'Add another report'}).click()
  await modal.getByRole('button',{name:'JSON / TXT file'}).click()
  await modal.locator('input[type=file]').setInputFiles({name:'fixture.json',mimeType:'application/json',buffer:Buffer.from(JSON.stringify({
    acn_num_ACN:'999991','Report 1.2_Synopsis':'Owlsignal note','Report 1_Narrative':'Synthetic owlsignal report.'
  }))})
  await modal.getByRole('button',{name:'Submit for indexing'}).click()
  await modal.getByText('Indexed successfully',{exact:true}).waitFor()
  await modal.getByRole('button',{name:'Close add report'}).click()
  await modal.waitFor({state:'hidden'})
  // Wait for the dialog's scheduled focus restoration before interacting again.
  await page.waitForFunction(()=>document.activeElement?.classList.contains('add-trigger'))
  await input.click()
  await input.fill('zebra')
  await page.getByRole('option',{name:'zebratrace',exact:true}).waitFor()
  for(const term of ['zebratrace','foxtrace','owlsignal']) await search(term,'Exact',1)
  const stats=await (await page.request.get(base+'/api/stats')).json()
  assert.equal(stats.document_count,29)
  assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1))
  assert.deepEqual(errors,[])
  console.log('REAL HTTP browser fixture passed: readiness, multiword autocomplete, exact AND, semantic expansions, nonoverlapping pages, report detail, empty results, all three ingestion formats and new-term visibility on mobile. Synthetic corpus; no production performance claim.')
} finally {
  await browser?.close()
  await stop(server)
  await stop(api)
}
