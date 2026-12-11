// Isolated video demonstration; no production API requests or source changes.
import { chromium } from 'playwright'
import { spawn } from 'node:child_process'
import { writeFileSync, mkdirSync } from 'node:fs'
import { setTimeout as sleep } from 'node:timers/promises'
const base='http://127.0.0.1:4178'
const server=spawn(process.execPath,['node_modules/vite/bin/vite.js','preview','--host','127.0.0.1','--port','4178','--strictPort'],{stdio:'inherit'})
let browser, session
let capturing=false, frames=[]
const hits=[
 {doc_id:1,acn:'DEMO-001',title:'Runway incursion during taxi clearance',snippet:'A flight crew reported crossing a runway holding position after receiving a misunderstood taxi clearance.',date:'2024-03',category:'Runway safety',score:.91,matched_terms:['runway','incursion']},
 {doc_id:2,acn:'DEMO-002',title:'Runway incursion identified by ground control',snippet:'The controller intervened when an aircraft approached an occupied runway, preventing a potential conflict.',date:'2023-11',category:'Air traffic control',score:.84,matched_terms:['runway','incursion']},
 {doc_id:3,acn:'DEMO-003',title:'Runway incursion in reduced visibility',snippet:'A crew described difficulty identifying the correct taxiway markings in low visibility near the active runway.',date:'2022-09',category:'Airport operations',score:.78,matched_terms:['runway','incursion']}
]
try {
 for(let i=0;i<60;i++){try{if((await fetch(base)).ok)break}catch{}if(i===59)throw Error('Server unavailable');await sleep(250)}
 browser=await chromium.launch({channel:'chrome',headless:true,args:['--disable-dev-shm-usage']})
 const page=await browser.newPage({viewport:{width:1920,height:1080},deviceScaleFactor:1,reducedMotion:'no-preference'})
 const errors=[]
 page.on('pageerror',e=>errors.push(String(e)))
 let checks=0
 await page.route('**/api/**',async route=>{
   const u=new URL(route.request().url());let status=200,body
   if(u.pathname==='/api/health')body={status:'ok'}
   else if(u.pathname==='/api/suggest'){
     const prefix=(u.searchParams.get('prefix')||'').toLowerCase()
     body={suggestions:['runway','runway incursion','runway lights'].filter(t=>t.startsWith(prefix))}
   }else if(u.pathname==='/api/search'){
     await sleep(280)
     body={query:u.searchParams.get('q'),mode:u.searchParams.get('mode'),page:Number(u.searchParams.get('page')),page_size:20,total:hits.length,elapsed_ms:0,results:hits}
   }else if(u.pathname==='/api/documents/1'){
     await sleep(180)
     body={doc_id:1,acn:'DEMO-001',synopsis:hits[0].title,narrative_1:'Illustrative scenario: the crew received a taxi clearance near an active runway. A misunderstood instruction led to an unintended crossing of the holding position. Ground control intervened and the crew stopped. This example demonstrates how AeroTrace displays a report narrative; it is not a real ASRS record.',metadata:{date:'202403',primary_problem:'Runway safety',source:'Synthetic demonstration'}}
   }else if(u.pathname==='/api/documents'&&route.request().method()==='POST'){
     status=202;body={job_id:'demo-index-01',status:'queued'}
   }else if(u.pathname==='/api/jobs/demo-index-01'){
     checks++;body=checks<2?{job_id:'demo-index-01',status:'running'}:{job_id:'demo-index-01',status:'succeeded',doc_id:42}
   }else{status=404;body={detail:'Not found'}}
   await route.fulfill({status,contentType:'application/json',body:JSON.stringify(body)})
 })
 await page.goto(base)
 await page.getByRole('heading',{name:'Aviation. On record.'}).waitFor()
 await page.getByRole('button',{name:'API connected'}).waitFor()
 await page.addStyleTag({content:'.timing{visibility:hidden!important} .health-button{visibility:hidden!important} html{scroll-behavior:smooth} *{cursor:none!important}'})
 await page.evaluate(()=>{
   const cursor=document.createElement('div')
   cursor.style.cssText='position:fixed;left:0;top:0;z-index:2147483647;width:22px;height:22px;border:2px solid #a83b24;border-radius:50%;background:#f5f3ed70;pointer-events:none;transform:translate(-50%,-50%);box-shadow:0 1px 6px #17233250'
   document.body.append(cursor)
   document.addEventListener('mousemove',e=>{cursor.style.left=e.clientX+'px';cursor.style.top=e.clientY+'px'},{passive:true})
 })
 await page.mouse.move(1820,970)
 await sleep(1000)
 const before=await page.locator('.cruise-aircraft').evaluate(el=>getComputedStyle(el).transform)
 await sleep(350)
 const after=await page.locator('.cruise-aircraft').evaluate(el=>getComputedStyle(el).transform)
 if(before===after)throw Error('Animation not moving')
 // Capture real compositor frames through the Chromium debugging protocol.
 mkdirSync('/tmp/aerotrace-frames',{recursive:true})
 session=await page.context().newCDPSession(page)
 session.on('Page.screencastFrame', async ({data,metadata,sessionId})=>{
   if(capturing && Number.isFinite(metadata.timestamp)){
     const file='frame-'+String(frames.length).padStart(5,'0')+'.jpg'
     writeFileSync('/tmp/aerotrace-frames/'+file,Buffer.from(data,'base64'))
     frames.push({file,time:metadata.timestamp})
   }
   await session.send('Page.screencastFrameAck',{sessionId}).catch(()=>{})
 })
 capturing=true
 await session.send('Page.startScreencast',{format:'jpeg',quality:95,maxWidth:1920,maxHeight:1080,everyNthFrame:1})
 await sleep(6500)
 let position={x:1820,y:970}
 async function glide(locator){
   await locator.scrollIntoViewIfNeeded()
   const b=await locator.boundingBox();if(!b)throw Error('Missing target')
   const end={x:b.x+b.width/2,y:b.y+b.height/2}
   for(let i=1;i<=16;i++){const t=i/16,e=t*t*(3-2*t);await page.mouse.move(position.x+(end.x-position.x)*e,position.y+(end.y-position.y)*e);await sleep(16)}
   position=end
 }
 async function click(locator){await glide(locator);await page.mouse.click(position.x,position.y)}
 const input=page.getByRole('combobox')
 await click(input)
 await input.pressSequentially('run',{delay:115})
 await page.getByRole('option',{name:'runway incursion',exact:true}).waitFor()
 await sleep(1350)
 await page.getByRole('option',{name:'runway incursion',exact:true}).click()
 await sleep(700)
 await click(page.getByRole('button',{name:'Search',exact:true}))
 await page.getByRole('heading',{name:'3 matching reports'}).waitFor()
 await sleep(2400)
 await click(page.getByRole('button',{name:hits[0].title}))
 await page.getByText('Illustrative scenario:',{exact:false}).waitFor()
 await page.getByRole('region',{name:'Incident report'}).evaluate(el=>el.scrollIntoView({behavior:'smooth',block:'center'}))
 await sleep(3400)
 await page.getByRole('button',{name:'Close',exact:true}).click()
 await page.evaluate(()=>window.scrollTo({top:0,behavior:'smooth'}))
 await sleep(800)
 await click(page.getByRole('button',{name:'Add report'}))
 const modal=page.getByRole('dialog',{name:'Add a report.'})
 await modal.waitFor()
 await sleep(1000)
 await modal.getByLabel('Synopsis').fill('Runway safety observation')
 await modal.getByLabel('Narrative').fill('Demonstration entry: a crew observed unclear taxiway markings near a runway holding point.')
 await sleep(1250)
 await modal.getByRole('button',{name:'Submit for indexing'}).click()
 await modal.getByText('Server confirmed document 42 is indexed.').waitFor()
 await sleep(2100)
 await modal.getByRole('button',{name:'Close add report'}).click()
 await click(page.getByRole('button',{name:'AeroTrace home'}))
 await page.evaluate(()=>window.scrollTo({top:0,behavior:'smooth'}))
 await sleep(3500)
 if(errors.length)throw Error(errors.join('; '))
 capturing=false
 await session.send('Page.stopScreencast')
 writeFileSync('/tmp/aerotrace-frames/frames.json',JSON.stringify(frames))
 if(frames.length<120)throw Error('Too few compositor frames '+frames.length)
 console.log('Captured '+frames.length+' timestamped browser frames across '+(frames.at(-1).time-frames[0].time)+' seconds')
}finally{
 if(session && capturing){capturing=false;await session.send('Page.stopScreencast').catch(()=>{})}
 await browser?.close()
 server.kill()
}
