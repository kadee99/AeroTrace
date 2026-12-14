// Browser-only fixture tests: no synthetic results enter the deployed app.
import assert from 'node:assert/strict'
import { spawn } from 'node:child_process'
import { mkdirSync } from 'node:fs'
import { join } from 'node:path'
import { chromium } from 'playwright'
import { measureCompletion } from './completion-timing.mjs'

const base = 'http://127.0.0.1:4178'
const server = spawn(process.execPath, ['node_modules/vite/bin/vite.js', 'preview', '--host', '127.0.0.1', '--port', '4178', '--strictPort'], { stdio: 'inherit' })
let browser
try {
  for (let i = 0; i < 60; i++) {
    try { if ((await fetch(base)).ok) break } catch {}
    if (i === 59) throw new Error('Preview failed to start')
    await new Promise(resolve => setTimeout(resolve, 250))
  }
  browser = await chromium.launch({channel: 'chrome', headless: true})
  const page = await browser.newPage({viewport:{width:1440,height:900}, reducedMotion:'reduce'})
  const errors = []
  page.on('pageerror', error => errors.push(String(error)))
  const publicReadOnly = process.env.VITE_PUBLIC_READ_ONLY === '1'
  const publicCode = publicReadOnly && process.env.TEST_CONTRIBUTOR_ACCESS === '1'
  let manualPosts=0, filePosts=0, jobChecks=0, healthChecks=0
  await page.route('**/api/**', async route => {
    const url = new URL(route.request().url())
    let body, status = 200
    if (url.pathname === '/api/health') { healthChecks++; if(healthChecks===1) {status=503;body={detail:'Unavailable'}} else body={status:'ok'} }
    else if (url.pathname === '/api/submission/access') body={mode:publicCode?'code':publicReadOnly?'read-only':'local'}
    else if (url.pathname === '/api/submission/unlock') {
      if (route.request().headers()['x-submission-code']==='fixture-code') body={token:'fixture.token',expires_in:1800}
      else {status=403;body={error:'Denied'}}
    }
    else if (url.pathname === '/api/documents' && route.request().method()==='POST') {
      if(publicCode) assert.equal(route.request().headers().authorization,'Bearer fixture.token')
      manualPosts++; assert.equal(route.request().postDataJSON().synopsis,'Test incident')
      status=202;body={job_id:'manual-1',status:'queued'}
    }
    else if (url.pathname === '/api/documents/upload' && route.request().method()==='POST') {
      if(publicCode) assert.equal(route.request().headers().authorization,'Bearer fixture.token')
      filePosts++; assert.match(route.request().headers()['content-type'],/multipart\/form-data/)
      status=202;body={job_id:'file-1',status:'queued'}
    }
    else if (url.pathname === '/api/jobs/manual-1') {
      if(publicCode) assert.equal(route.request().headers().authorization,'Bearer fixture.token')
      jobChecks++; if(jobChecks===1) {status=503;body={detail:'Temporary outage'}}
      else body={job_id:'manual-1',status:'succeeded',doc_id:42}
    }
    else if (url.pathname === '/api/jobs/file-1') body={job_id:'file-1',status:'failed',error:'Invalid report'}
    else if (url.pathname === '/api/suggest') body = {suggestions:['runway','runway incursion','runway lights']}
    else if (url.pathname === '/api/search') {
      const pageNumber = Number(url.searchParams.get('page'))
      body = {query:url.searchParams.get('q'),mode:url.searchParams.get('mode'),page:pageNumber,page_size:20,total:21,elapsed_ms:2.5,
        results:Array.from({length:pageNumber===1?20:1},(_,i)=>({doc_id:(pageNumber-1)*20+i+1,acn:String(10001+(pageNumber-1)*20+i),title:pageNumber===1 && i===1 ? 'Runway '+ 'LongReportTitle'.repeat(11) : 'Runway incident '+((pageNumber-1)*20+i+1),snippet:'Browser test fixture: runway report.',date:'2020-01',category:'Runway',score:0.5,matched_terms:['runway']}))}
    } else if (url.pathname === '/api/documents/1' || url.pathname === '/api/documents/2') { const doc_id=Number(url.pathname.split('/').at(-1)); body={doc_id,acn:String(10000+doc_id),synopsis:'Fixture report',narrative_1:'Geometry fixture narrative.'} }
    else if (url.pathname === '/api/documents/21') body = {doc_id:21,acn:'10021',synopsis:'Runway incident 21',narrative_1:'Browser test fixture narrative. <img src=x onerror=alert(1)>',metadata:{date:'202001'}}
    else {status=404;body={detail:'Not found'}}
    await route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)})
  })
  await page.goto(base)
  await page.getByRole('button',{name:'API offline · retry'}).click()
  await page.getByRole('button',{name:'API connected'}).waitFor()
  await page.getByRole('heading',{name:'Aviation. On record.'}).waitFor()
  const artifactDir = process.env.BROWSER_ARTIFACTS
  if (artifactDir) mkdirSync(artifactDir, {recursive:true})
  const capture = async name => { if (artifactDir) await page.screenshot({path:join(artifactDir,name+'.png'),fullPage:true}) }
  const noOverflow = async label => {
    const geometry = await page.evaluate(() => ({scroll:document.documentElement.scrollWidth,viewport:window.innerWidth}))
    assert.ok(geometry.scroll <= geometry.viewport+1, label+': horizontal overflow '+JSON.stringify(geometry))
    console.log(label, JSON.stringify(geometry))
  }
  for (const width of [1440,1024,768,640,390,320]) {
    await page.setViewportSize({width,height:900})
    await noOverflow('landing '+width)
    assert.ok(await page.getByRole('combobox').isVisible())
    if (width===1440 || width===390) await capture('landing-'+width)
  }
  await page.setViewportSize({width:1440,height:900})
  const aircraft = page.locator('.cruise-aircraft')
  const strip = page.locator('.recorder-trace')
  assert.equal(await page.locator('.brand-glyph img').evaluate(img=>img.complete && img.naturalWidth>0),true)
  assert.equal(await page.locator('.brand-glyph img').getAttribute('src'),'/recorder-mark.svg')
  assert.equal(await page.locator('link[rel=icon]').getAttribute('href'),'/favicon.svg')
  const insignia = await page.request.get(base+'/recorder-mark.svg')
  assert.ok(insignia.ok() && (await insignia.text()).includes('Flight recorder signature'))
  const wordmark = page.locator('.brand-wordmark')
  assert.equal(await wordmark.getAttribute('src'),'/aerotrace-wordmark.svg')
  assert.equal(await wordmark.evaluate(img=>img.complete && img.naturalWidth>0),true)
  assert.ok((await page.request.get(base+'/aerotrace-wordmark.svg')).ok())
  assert.ok((await page.request.get(base+'/favicon.svg')).ok())
  const art = await page.request.get(base+'/aircraft.svg')
  assert.ok(art.ok() && (await art.text()).includes('Illustrative twin-engine swept-wing passenger jet'))
  assert.equal(await page.locator('.airframe-art').getAttribute('href'),'/aircraft.svg')
  assert.equal(await strip.evaluate(el=>getComputedStyle(el).animationName),'none')
  const nearClouds = page.locator('.cloud-near')
  const farClouds = page.locator('.cloud-far')
  assert.equal(await aircraft.evaluate(el => getComputedStyle(el).animationName), 'none', 'reduced motion must be static')
  assert.equal(await nearClouds.evaluate(el => getComputedStyle(el).animationName), 'none')
  await page.emulateMedia({reducedMotion:'no-preference'})
  const oldDrawing = await page.locator('.flight-drawing').elementHandle()
  await page.getByRole('button',{name:'Replay flight scene'}).click()
  assert.equal(await oldDrawing.evaluate(el => el.isConnected), false, 'replay replaces scene')
  assert.equal(await aircraft.evaluate(el => getComputedStyle(el).animationIterationCount), 'infinite')
  const midClouds = page.locator('.cloud-mid')
  const durations = await Promise.all([nearClouds,midClouds,farClouds].map(node=>node.evaluate(el=>parseFloat(getComputedStyle(el).animationDuration))))
  assert.deepEqual(durations,[9,14,22],'near, middle and distant cloud layers have distinct stronger parallax')
  const flightEnvelope = await aircraft.evaluate(el=>{
    const animation = el.getAnimations().find(a=>a.animationName==='cruise-drift')
    if(!animation) throw new Error('Flight motion missing')
    const saved = animation.currentTime
    const duration = Number(animation.effect.getComputedTiming().duration)
    const frame = el.closest('.film-frame').getBoundingClientRect()
    const samples = []
    for(let i=0;i<=20;i++){
      animation.currentTime=duration*i/20
      const bounds=el.getBoundingClientRect()
      samples.push({x:bounds.x,y:bounds.y,inside:bounds.left>=frame.left-2 && bounds.top>=frame.top-2 && bounds.right<=frame.right+2 && bounds.bottom<=frame.bottom+2})
    }
    animation.currentTime=saved
    return {inside:samples.every(s=>s.inside),travelX:Math.max(...samples.map(s=>s.x))-Math.min(...samples.map(s=>s.x)),travelY:Math.max(...samples.map(s=>s.y))-Math.min(...samples.map(s=>s.y))}
  })
  assert.ok(flightEnvelope.inside,'aircraft stays in frame throughout its full motion cycle')
  assert.ok(flightEnvelope.travelX>20 && flightEnvelope.travelY>8,'aircraft has a visibly larger motion arc')
  console.log('Enhanced motion: 9/14/22s parallax and full-cycle aircraft bounds passed.',JSON.stringify(flightEnvelope))
  const before = await Promise.all([aircraft,nearClouds,farClouds,strip].map(node=>node.evaluate(el=>getComputedStyle(el).transform)))
  await page.waitForTimeout(650)
  const after = await Promise.all([aircraft,nearClouds,farClouds,strip].map(node=>node.evaluate(el=>getComputedStyle(el).transform)))
  for (let i=0;i<4;i++) assert.notEqual(before[i],after[i],'each visual layer actually moves')
  const jet = await aircraft.boundingBox(), frame = await page.locator('.film-frame').boundingBox()
  assert.ok(jet && frame && jet.x>=frame.x-2 && jet.y>=frame.y-2 && jet.x+jet.width<=frame.x+frame.width+2 && jet.y+jet.height<=frame.y+frame.height+2,'aircraft stays within composition')
  await capture('above-clouds-motion')
  await page.getByRole('button',{name:'Pause flight animation'}).click()
  for(const node of [aircraft,nearClouds,farClouds,strip]) assert.equal(await node.evaluate(el=>getComputedStyle(el).animationPlayState),'paused')
  const paused = await nearClouds.evaluate(el=>getComputedStyle(el).transform)
  await page.waitForTimeout(250)
  assert.equal(await nearClouds.evaluate(el=>getComputedStyle(el).transform),paused)
  await page.getByRole('button',{name:'Resume flight animation'}).click()
  assert.equal(await nearClouds.evaluate(el=>getComputedStyle(el).animationPlayState),'running')
  await page.emulateMedia({reducedMotion:'reduce'})
  assert.equal(await aircraft.evaluate(el=>getComputedStyle(el).animationName),'none')
  assert.equal(await strip.evaluate(el=>getComputedStyle(el).animationName),'none')
  assert.equal(await nearClouds.evaluate(el=>getComputedStyle(el).animationName),'none')
  await page.getByRole('button',{name:'Motion disabled by system preference'}).waitFor()
  assert.ok(await page.getByRole('button',{name:'Motion disabled by system preference'}).isDisabled())
  console.log('Cloud film: actual parallax and aircraft movement, replay, pause/resume, frame bounds and reduced motion passed.')
  await page.route('**/api/search?**',route=>route.fulfill({status:503,contentType:'application/json',body:'{"detail":"Not ready"}'}))
  await page.getByRole('combobox').fill('engine')
  await page.getByRole('button',{name:'Search',exact:true}).click()
  await page.getByText('The search service is not ready or connected.',{exact:false}).waitFor()
  assert.equal(await page.getByText('No matching reports',{exact:true}).count(),0)
  await page.unroute('**/api/search?**')
  await page.getByRole('button',{name:'AeroTrace home'}).click()
  console.log('Unavailable backend correctly distinguished from zero results.')
  const sample = await measureCompletion(page,'run')
  assert.equal(sample.error,undefined)
  assert.equal(sample.suggestions.length,3)
  assert.ok(sample.elapsed_ms>=0)
  console.log('Completion timing probe: fixture measurement captured; not production evidence.')
  const input = page.getByRole('combobox')
  await input.fill('')
  await input.fill('run')
  await page.getByRole('option',{name:'runway',exact:true}).waitFor()
  await input.fill('engine run')
  await page.getByRole('option',{name:'runway',exact:true}).waitFor()
  await input.fill('run')
  await page.getByRole('option',{name:'runway',exact:true}).waitFor()
  await input.press('ArrowDown')
  await input.press('Enter')
  assert.equal(await input.inputValue(),'runway ')
  await input.press('Enter')
  await page.getByRole('heading',{name:'21 matching reports'}).waitFor()
  for (const width of [1440,390,320]) {
    await page.setViewportSize({width,height:900})
    const sizes=[]
    for (const button of [page.getByRole('button',{name:'Runway incident 1',exact:true}),page.getByRole('button',{name:/Runway LongReportTitle/})]) {
      await button.click()
      await page.getByText('Geometry fixture narrative.').waitFor()
      await noOverflow('report detail '+width)
      sizes.push(await page.locator('.report-panel').evaluate(el=>({panel:el.getBoundingClientRect().width,close:el.querySelector('.report-head button').getBoundingClientRect().width, height:el.querySelector('.report-head button').getBoundingClientRect().height})))
      await page.getByRole('button',{name:'Close',exact:true}).click()
    }
    assert.deepEqual(sizes[0],sizes[1],'Report panel and Close control must not resize with title length')
    assert.equal(sizes[0].close,96)
  }
  await page.setViewportSize({width:1440,height:900})
  await page.getByRole('button',{name:'Next'}).click()
  await page.getByText('Page 2 of 2').waitFor()
  await page.getByRole('button',{name:'Runway incident 21'}).click()
  await page.getByText('Browser test fixture narrative.',{exact:false}).waitFor()
  assert.equal(await page.locator('.report-panel img').count(),0,'Report markup must remain plain text')
  await page.getByRole('button',{name:'Close'}).click()
  assert.equal(await page.getByRole('region',{name:'Incident report'}).count(),0)
  for (const width of [1440,768,390,320]) {
    await page.setViewportSize({width,height:900})
    await noOverflow('results '+width)
    if (width===1440 || width===390) await capture('results-fixture-'+width)
  }
  await page.setViewportSize({width:390,height:844})
  if (publicReadOnly && !publicCode) {
    await page.getByRole('button',{name:'Read-only demo'}).click()
    const dialog=page.getByRole('dialog',{name:'Public archive.'})
    await dialog.waitFor()
    await dialog.getByText('This public deployment is read-only', {exact:false}).waitFor()
    assert.equal(await dialog.locator('form').count(),0)
    assert.equal(manualPosts+filePosts,0)
    await dialog.getByRole('button',{name:'Return to archive'}).click()
    assert.deepEqual(errors,[])
    console.log('Public deployment UI: clear read-only notice and no misleading submission form.')
  } else {
  await page.getByRole('button',{name:'Add report'}).click()
  const modal=page.getByRole('dialog',{name:'Add a report.'})
  await modal.waitFor()
  if(publicCode){
    await modal.getByLabel('Contributor access code').fill('wrong')
    await modal.getByRole('button',{name:'Unlock report submission'}).click()
    await modal.getByRole('alert').waitFor()
    assert.equal(await modal.getByLabel('Synopsis').count(),0)
    await modal.getByLabel('Contributor access code').fill('fixture-code')
    await modal.getByRole('button',{name:'Unlock report submission'}).click()
  }
  await modal.getByLabel('Synopsis').fill('Test incident')
  await modal.getByLabel('Narrative').fill('A fixture narrative for browser testing.')
  await noOverflow('add report mobile')
  await capture('add-report-mobile')
  await modal.getByRole('button',{name:'Submit for indexing'}).click()
  await modal.getByRole('button',{name:'Check job status'}).waitFor()
  assert.equal(manualPosts,1)
  await modal.getByRole('button',{name:'Check job status'}).click()
  await modal.getByText('Server confirmed document 42 is indexed.').waitFor()
  assert.equal(manualPosts,1)
  await modal.getByRole('button',{name:'Add another report'}).click()
  await modal.getByRole('button',{name:'JSON / TXT file'}).click()
  await modal.locator('input[type=file]').setInputFiles({name:'report.txt',mimeType:'text/plain',buffer:Buffer.from('fixture narrative')})
  await modal.getByRole('button',{name:'Submit for indexing'}).click()
  await modal.getByText('Invalid report',{exact:true}).waitFor()
  assert.equal(filePosts,1)
  await modal.getByRole('button',{name:'Close add report'}).click()
  await modal.waitFor({state:'hidden'})
  assert.deepEqual(errors,[])
  console.log('Report submission: manual, multipart, retry status without repost, failed job and mobile dialog passed.')
  }
  console.log('Browser smoke: responsive layout, keyboard autocomplete, pagination and detail passed.')
} finally {
  await browser?.close()
  server.kill()
}
