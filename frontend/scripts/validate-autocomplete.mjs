// Run against a real running frontend and its actual backend; no mocks.
import { chromium } from 'playwright'
import { writeFileSync } from 'node:fs'
import { measureCompletion } from '../tests/completion-timing.mjs'

const base = process.env.AEROTRACE_URL || 'http://127.0.0.1:5173'
const prefixes = process.argv.slice(2)
if (!prefixes.length) prefixes.push('run','eng','app')
if (prefixes.some(p=>!/^[a-z0-9]{2,40}$/i.test(p))) throw new Error('Pass 2–40 character ASCII prefixes')
const browser = await chromium.launch({channel:'chrome',headless:true})
try {
  const page = await browser.newPage({viewport:{width:1440,height:900},reducedMotion:'reduce'})
  await page.goto(base)
  const samples = []
  for (const prefix of prefixes) {
    for (let i=0;i<5;i++) samples.push(await measureCompletion(page,prefix))
  }
  const passed = samples.every(s=>!s.error && s.suggestions.length>=3 && s.suggestions.length<=5 && s.elapsed_ms<100)
  const report = {base_url:base, browser:browser.version(), platform:process.platform,
    methodology:'Final real key input event to matching visible options after two animation frames; includes debounce, request, DOM update and rendering opportunity. Not a direct display hardware measurement. Earlier prefix pretyped; warm session. Select prefixes known to have at least three matches.',
    samples, passed}
  const payload = JSON.stringify(report,null,2)
  writeFileSync('live-autocomplete.json',payload+'\n')
  console.log(payload)
  if (!passed) process.exitCode=1
} finally { await browser.close() }
