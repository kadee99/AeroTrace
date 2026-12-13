// Measure real browser keystroke-to-visible-suggestion latency.
// Run against a built frontend connected to the intended live API.
// No interception, synthetic responses, or application instrumentation.
import { chromium } from 'playwright'
import { parseArgs } from 'node:util'
import { writeFile } from 'node:fs/promises'
import { platform, release, arch } from 'node:os'
import { performance } from 'node:perf_hooks'

const { values } = parseArgs({options:{
  base:{type:'string',default:'http://127.0.0.1:4173'},
  prefix:{type:'string',multiple:true},
  passes:{type:'string',default:'10'},
  output:{type:'string',default:'autocomplete-browser.json'},
  commit:{type:'string'},
}})
const base = new URL(values.base)
if (!['http:','https:'].includes(base.protocol) || base.username || base.password ||
    base.pathname !== '/' || base.search || base.hash) throw Error('Base must be an HTTP(S) origin')
const prefixes = values.prefix ?? ['run','eng','appro','weath','land']
const passes = Number(values.passes)
if (!Number.isInteger(passes) || passes < 1 || passes > 30 ||
    !prefixes.length || prefixes.length > 20 || new Set(prefixes).size !== prefixes.length ||
    prefixes.some(p => !/^[a-z0-9]{2,79}$/.test(p))) throw Error('Use 1–20 distinct lowercase alphanumeric prefixes and 1–30 passes')

const report = {
  kind:'live_browser_autocomplete',
  measured_at_utc:new Date().toISOString(),
  platform:platform()+' '+release()+' '+arch(),
  base_url:base.origin,
  reported_release_commit:values.commit ?? null,
  passes,
  target_ms:100,
  scope:'Final physical key input event to the second animation frame after visible matching listbox options; includes debounce, HTTP, React and rendering; excludes typing earlier characters and automation overhead before final key input.',
  corpus_evidence:'Record the audited runtime generation separately; this benchmark alone does not establish full-corpus identity.',
  passed:false,
  queries:[],
}
let browser
try {
  browser=await chromium.launch({channel:'chrome',headless:true})
  const page=await browser.newPage({viewport:{width:1440,height:900},reducedMotion:'reduce'})
  await page.goto(base.origin)
  await page.getByRole('button',{name:'Archive ready',exact:true}).waitFor({timeout:15000})
  const input=page.getByRole('combobox')
  // Read-only snapshot metadata; no benchmark requests before measurement.
  const stats=await page.request.get(base.origin+'/api/stats')
  if (!stats.ok()) throw Error('Runtime stats unavailable')
  const before=await stats.json()
  if (!Number.isInteger(before.document_count) || before.document_count <= 0 ||
      before.autocomplete_ready !== true) throw Error('Autocomplete or corpus not ready')
  report.document_count=before.document_count
  report.term_count=before.term_count
  for (const prefix of prefixes) {
    const samples=[]
    for(let repeat=0;repeat<passes;repeat++){
      await input.fill('')
      await page.locator('#suggestions').waitFor({state:'hidden'})
      // Start with the preceding characters. Observe only the final key event.
      await input.fill(prefix.slice(0,-1))
      await page.evaluate(expected=>{
        const field=document.querySelector('#search-input')
        const list=document.querySelector('#suggestions')
        if (!field || !list) throw Error('Search controls not found')
        window.__aerotraceTiming=new Promise((resolve,reject)=>{
          let started=null, scheduled=false, sawCleared=false, observer
          const cleanup=()=>{
            clearTimeout(timer)
            field.removeEventListener('input',onInput,true)
            observer.disconnect()
          }
          const visibleOptions=()=>{
            if (field.value!==expected || list.hidden || field.getAttribute('aria-expanded')!=='true') return []
            return Array.from(list.querySelectorAll('[role=option]'))
              .filter(node=>node.getClientRects().length>0)
              .map(node=>node.textContent.trim())
          }
          const check=()=>{
            if(started===null || scheduled) return
            if(list.hidden || field.getAttribute('aria-expanded')!=='true' || !list.querySelector('[role=option]')) sawCleared=true
            if(!sawCleared) return
            const options=visibleOptions()
            if(!options.length || !options.every(term=>term.startsWith(expected))) return
            scheduled=true
            requestAnimationFrame(()=>requestAnimationFrame(()=>{
              const current=visibleOptions()
              if(!current.length || !current.every(term=>term.startsWith(expected))){
                scheduled=false; return
              }
              cleanup()
              resolve({ms:performance.now()-started,suggestions:current})
            }))
          }
          const onInput=event=>{
            if(event.isTrusted && field.value===expected){
              started=performance.now()
              sawCleared=list.hidden || field.getAttribute('aria-expanded')!=='true' || !list.querySelector('[role=option]')
              // Require a cleared dropdown before accepting the new result.
              queueMicrotask(check)
            }
          }
          const timer=setTimeout(()=>{cleanup();reject(Error('No matching visible suggestions: '+expected))},5000)
          observer=new MutationObserver(check)
          observer.observe(list,{subtree:true,childList:true,attributes:true,characterData:true})
          observer.observe(field,{attributes:true,attributeFilter:['aria-expanded']})
          field.addEventListener('input',onInput,true)
        })
      },prefix)
      const started=performance.now()
      await input.press(prefix.slice(-1))
      const sample=await page.evaluate(()=>window.__aerotraceTiming)
      if (!Number.isFinite(sample.ms) || sample.ms<0 ||
          sample.suggestions.length>5 || new Set(sample.suggestions).size!==sample.suggestions.length)
        throw Error('Invalid measurement or suggestions')
      samples.push({...sample,automation_elapsed_ms:performance.now()-started})
    }
    // Compare visible results with the actual endpoint only after timing.
    const response=await page.request.get(base.origin+'/api/suggest?'+new URLSearchParams({prefix,limit:'5'}))
    if(!response.ok()) throw Error('Suggestion endpoint failed')
    const {suggestions}=await response.json()
    if(!Array.isArray(suggestions) || !suggestions.length ||
        samples.some(s=>JSON.stringify(s.suggestions)!==JSON.stringify(suggestions)))
      throw Error('Browser suggestions do not match live endpoint: '+prefix)
    const sorted=samples.map(s=>s.ms).sort((a,b)=>a-b)
    const mid=Math.floor(sorted.length/2)
    report.queries.push({
      prefix,samples,first_ms:samples[0].ms,
      median_ms:sorted.length%2?sorted[mid]:(sorted[mid-1]+sorted[mid])/2,
      p95_ms:sorted[Math.ceil(sorted.length*.95)-1],
      max_ms:sorted.at(-1),
      all_samples_below_target:sorted.at(-1)<100,
      suggestion_count:suggestions.length,
    })
  }
  const after=await (await page.request.get(base.origin+'/api/stats')).json()
  if (after.document_count!==before.document_count || after.term_count!==before.term_count)
    throw Error('Runtime corpus changed during measurement')
  report.passed=report.queries.every(q=>q.all_samples_below_target)
} catch(error) {
  report.error=String(error)
} finally {
  await browser?.close()
  await writeFile(values.output,JSON.stringify(report,null,2)+'\n','utf8')
  console.log(JSON.stringify({...report,queries:report.queries.map(({samples,...q})=>q)},null,2))
}
process.exitCode=report.passed?0:1
