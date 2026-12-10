import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { ArrowDownRight, ArrowLeft, ArrowRight, ArrowUpRight, CircleAlert, FileText, Pause, Play, Search, X } from 'lucide-react'
import * as api from './api'
import AddReport from './AddReport'
import type { Detail, Hit, Mode, SearchResponse } from './api'

const TOPICS = ['Runway incursion', 'Engine failure', 'Approach deviation', 'Loss of separation']
const message = (error: unknown) => error instanceof Error ? error.message : 'Something went wrong. Try again.'
const number = new Intl.NumberFormat('en-US')
function finalWord(value: string) { return value.match(/[a-z0-9/-]+$/i)?.[0] ?? '' }
function complete(value: string, term: string) {
  const last = finalWord(value)
  return (last ? value.slice(0, -last.length) : value) + term + ' '
}
function Mark({ text, terms }: { text: string; terms: string[] }) {
  const escaped = terms.filter(Boolean).sort((a,b) => b.length - a.length).map(t => t.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'))
  if (!escaped.length) return <>{text}</>
  const chunks = text.split(new RegExp('\\b(' + escaped.join('|') + ')\\b', 'gi'))
  return <>{chunks.map((part, i) => i % 2 ? <mark key={i}>{part}</mark> : part)}</>
}
function FlightPlate() {
  const [sequence, setSequence] = useState(0)
  const [paused, setPaused] = useState(false)
  const [reduced, setReduced] = useState(() => window.matchMedia('(prefers-reduced-motion: reduce)').matches)
  const [visible, setVisible] = useState(!document.hidden)
  useEffect(() => {
    const preference = window.matchMedia('(prefers-reduced-motion: reduce)')
    const motion = () => setReduced(preference.matches)
    const visibility = () => setVisible(!document.hidden)
    preference.addEventListener('change',motion)
    document.addEventListener('visibilitychange',visibility)
    return () => {
      preference.removeEventListener('change',motion)
      document.removeEventListener('visibilitychange',visibility)
    }
  }, [])
  return <figure className="flight-plate" data-motion={paused || reduced || !visible ? 'paused' : 'playing'}>
    <div className="plate-top"><span>FIELD NOTES / 001</span><div className="plate-controls"><button className="replay" type="button" onClick={() => setSequence(n => n + 1)} aria-label="Replay approach illustration"><span className="replay-symbol" aria-hidden="true">↻</span> Replay</button><button className="replay motion-control" type="button" disabled={reduced} aria-label={reduced ? 'Motion disabled by system preference' : paused ? 'Resume ambient flight animation' : 'Pause ambient flight animation'} onClick={() => setPaused(value => !value)}>{paused || reduced ? <Play size={12}/> : <Pause size={12}/>} {reduced ? 'Static' : paused ? 'Resume' : 'Pause'}</button></div></div>
    <svg key={sequence} className="flight-drawing" viewBox="0 0 520 390" role="img" aria-label="Illustrative overhead aircraft and runway approach schematic, not real incident data">
      <defs>
        <pattern id="survey" width="36" height="36" patternUnits="userSpaceOnUse"><path d="M36 0H0V36" fill="none" stroke="#9aaab8" strokeOpacity=".1"/></pattern>
        <pattern id="hatch" width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(45)"><path d="M0 0V6" stroke="#bac8d4" strokeOpacity=".28" strokeWidth="1"/></pattern>
        <linearGradient id="airframe" x1="0" x2="1" y1="0" y2=".15"><stop stopColor="#8296a8"/><stop offset=".43" stopColor="#e9eef0"/><stop offset=".62" stopColor="#d6dfe6"/><stop offset="1" stopColor="#8da2b5"/></linearGradient>
        <linearGradient id="runway-surface" x1="0" x2="0" y1="0" y2="1"><stop stopColor="#344a5b"/><stop offset=".5" stopColor="#263747"/><stop offset="1" stopColor="#1d2c3a"/></linearGradient>
      </defs>
      <rect x="18" y="16" width="484" height="358" fill="url(#survey)"/>
      <g aria-hidden="true" className="ambient-layer">
        <path d="M52 255C13 170 70 68 180 47C319 19 465 60 477 155C491 254 363 341 235 351C135 361 77 315 52 255Z" fill="none" stroke="#8ba0b0" strokeWidth=".8" strokeDasharray="3 6" opacity=".62"/>
        <path className="ambient-orbit" pathLength="1" d="M52 255C13 170 70 68 180 47C319 19 465 60 477 155C491 254 363 341 235 351C135 361 77 315 52 255Z" fill="none" stroke="#ee7856" strokeWidth="1.6" strokeLinecap="round"/>
        <g className="ambient-aircraft">
          <circle r="15" fill="#ee7856" opacity=".13"/>
          <circle r="10" fill="none" stroke="#f3b298" strokeWidth=".65" opacity=".8"/>
          <path d="M11 0L-2 -2L-6 -9L-8 -9L-6 -2L-11 -1L-12 -4L-14 -4L-13 0L-14 4L-12 4L-11 1L-6 2L-8 9L-6 9L-2 2Z" fill="#fff4e7"/>
        </g>
        <g className="ambient-sweep" fill="none" stroke="#b8c8d4" opacity=".28">
          <path d="M264 211L264 63A148 148 0 0 1 309 70Z" fill="#b8c8d4" fillOpacity=".055" stroke="none"/>
          <path d="M264 211V63" strokeWidth=".85"/>
        </g>
        <circle className="ambient-beacon" cx="52" cy="255" r="6" fill="none" stroke="#ee7856" strokeWidth="1"/>
      </g>
      <g className="survey-lines" fill="none" stroke="#8095a7" strokeWidth=".65" opacity=".32">
        <path d="M25 90C94 37 161 118 230 69S390 12 490 52M25 103C93 51 165 131 234 82S390 25 490 65M25 116C93 64 170 144 239 95S390 38 490 78"/>
        <path d="M24 334C96 292 116 364 201 332S315 279 367 319S451 370 498 342M24 347C96 305 116 377 201 345S315 292 367 332S451 383 498 355"/>
        <circle cx="264" cy="211" r="109" strokeDasharray="2 6"/><circle cx="264" cy="211" r="148" strokeDasharray="1 7"/>
      </g>
      <g transform="translate(264 211) rotate(-28)" stroke="#9aaab8" strokeWidth=".8" fill="none">
        <path d="M-210-41H210V41H-210Z" strokeDasharray="2 5" opacity=".5"/>
        <path d="M-210-29H210V29H-210Z" fill="url(#runway-surface)"/>
        <path d="M-196 0H196" stroke="#d7dfe3" strokeWidth="1.2" strokeDasharray="17 12"/>
        <path d="M-196-22V22M-191-22V22M-186-22V22M-181-22V22M181-22V22M186-22V22M191-22V22M196-22V22" stroke="#d7dfe3" strokeWidth="1.7"/>
        <path d="M-210-36H210M-210 36H210" opacity=".55"/>
        <path d="M-210 41L-238 69M210-41L238-69" strokeDasharray="3 4"/>
        <text x="-163" y="-8" fill="#d7dfe3" stroke="none" fontSize="12" fontFamily="monospace">09</text>
        <text x="150" y="18" fill="#d7dfe3" stroke="none" fontSize="12" fontFamily="monospace">27</text>
      </g>
      <path d="M39 322Q117 280 165 253Q216 222 280 201T470 96" fill="none" stroke="#ee7856" strokeWidth="1.25" strokeDasharray="4 6" opacity=".65"/>
      <path className="approach-trace" pathLength="1" d="M39 322Q117 280 165 253Q216 222 280 201T470 96" fill="none" stroke="#f38d68" strokeWidth="2.3" strokeLinecap="round"/>
      <g className="aircraft-arrival">
      <g transform="translate(270 200) rotate(62)" stroke="#e3e8e8" strokeWidth="1.25" strokeLinejoin="round">
        <path d="M0-84C-5-84-8-73-9-58L-10-17L-70 25L-70 34L-10 10L-8 61L-28 76L-28 83L-5 76L0 83L5 76L28 83L28 76L8 61L10 10L70 34L70 25L10-17L9-58C8-73 5-84 0-84Z" fill="url(#airframe)"/>
        <path d="M0-76V68M-9-56H9M-10-17L-10 10M10-17V10" stroke="#617383" fill="none"/>
        <path d="M-36 14L-36 31M36 14V31" stroke="#617383" strokeWidth="5" strokeLinecap="round"/>
        <path d="M-6-61Q0-66 6-61" fill="none" stroke="#1b2b3a" strokeWidth="2"/>
        <path d="M-62 26L-20-4M62 26L20-4M-8 48H8M-8-42H8" stroke="#617383" strokeWidth=".65" fill="none"/>
        <circle cx="-70" cy="28" r="1.7" fill="#ee7856" stroke="none"/><circle cx="70" cy="28" r="1.7" fill="#ee7856" stroke="none"/>
      </g>
      </g>
      <g className="plate-annotation" stroke="#acbbc6" strokeWidth=".75" fill="none"><path d="M270 200L326 103H454"/><path d="M119 278L77 208H36"/><path d="M412 129L454 166V215"/><path d="M32 25V47M21 36H43M488 345V367M477 356H499"/></g>
      <g className="plate-annotation" fill="#e3e8e8" fontSize="10" fontFamily="monospace" letterSpacing=".7"><text x="329" y="95">AIRCRAFT</text><text x="36" y="199">APPROACH</text><text x="420" y="230">RWY 09/27</text><text x="39" y="353">NOT TO SCALE</text></g>
      <g className="plate-annotation" fill="#ee7856"><circle cx="119" cy="278" r="3"/><circle cx="270" cy="200" r="3"/><circle cx="412" cy="129" r="3"/></g>
      <g className="plate-annotation"><rect x="426" y="303" width="50" height="28" fill="url(#hatch)" stroke="#65788a" strokeWidth=".7"/><path d="M426 339H476M426 335V343M451 335V343M476 335V343" stroke="#acbbc6" strokeWidth=".75"/><text x="451" y="352" fill="#acbbc6" fontSize="8" fontFamily="monospace" textAnchor="middle">SCHEMATIC</text></g>
    </svg>
    <figcaption><span>FIG. 01 <b>Approach geometry</b></span><span>Illustrative motion · not live flight data</span></figcaption>
  </figure>
}

export default function App() {
  const [query, setQuery] = useState('')
  const [mode, setMode] = useState<Mode>('exact')
  const [health, setHealth] = useState<'checking'|'online'|'offline'>('checking')
  const [healthCheck, setHealthCheck] = useState(0)
  const [suggestions, setSuggestions] = useState<string[]>([])
  const [active, setActive] = useState(-1)
  const [focused, setFocused] = useState(false)
  const [result, setResult] = useState<SearchResponse | null>(null)
  const [submitted, setSubmitted] = useState<{query:string; mode:Mode; page:number} | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [selected, setSelected] = useState<Hit | null>(null)
  const [report, setReport] = useState<Detail | null>(null)
  const [detailError, setDetailError] = useState('')
  const [detailLoading, setDetailLoading] = useState(false)
  const searchRequest = useRef<AbortController | null>(null)
  const detailRequest = useRef<AbortController | null>(null)
  const field = useRef<HTMLInputElement>(null)
  const heading = useRef<HTMLHeadingElement>(null)
  const detailHeading = useRef<HTMLHeadingElement>(null)
  const lastReportButton = useRef<HTMLButtonElement | null>(null)
  const suggestRequest = useRef<AbortController | null>(null)
  const suggestionTimer = useRef<number | null>(null)
  const prefix = finalWord(query)
  const open = focused && suggestions.length > 0

  useEffect(() => {
    const controller = new AbortController()
    setHealth('checking')
    api.health(controller.signal).then(() => setHealth('online')).catch(() => {
      if (!controller.signal.aborted) setHealth('offline')
    })
    return () => controller.abort()
  }, [healthCheck])
  useEffect(() => () => { searchRequest.current?.abort(); detailRequest.current?.abort() }, [])
  useEffect(() => {
    setSuggestions([]); setActive(-1)
    if (!focused || !prefix || prefix.length > 80) return
    const controller = new AbortController()
    suggestRequest.current = controller
    const timer = window.setTimeout(() => {
      api.suggest(prefix, controller.signal).then(items => {
        if (!controller.signal.aborted) setSuggestions(items)
      }).catch(() => { if (!controller.signal.aborted) setSuggestions([]) })
    }, 25)
    suggestionTimer.current = timer
    return () => { window.clearTimeout(timer); controller.abort() }
  }, [query, prefix, focused])
  useEffect(() => { if (selected) detailHeading.current?.focus() }, [selected])

  function clearSuggestions() {
    suggestRequest.current?.abort()
    if (suggestionTimer.current !== null) window.clearTimeout(suggestionTimer.current)
    setSuggestions([]); setActive(-1)
  }
  function pick(term: string) {
    setQuery(value => complete(value, term).slice(0, 512)); clearSuggestions(); field.current?.focus()
  }
  async function runSearch(value: string, selectedMode: Mode, page = 1) {
    const clean = value.trim()
    if (!clean) { field.current?.focus(); return }
    searchRequest.current?.abort(); detailRequest.current?.abort()
    const controller = new AbortController()
    searchRequest.current = controller
    setQuery(clean); setMode(selectedMode); setSubmitted({query: clean, mode: selectedMode, page})
    setLoading(true); setError(''); setResult(null); setSelected(null); setFocused(false); clearSuggestions()
    try {
      const data = await api.search(clean, selectedMode, page, controller.signal)
      if (!controller.signal.aborted) { setResult(data); setLoading(false); requestAnimationFrame(() => { if (!controller.signal.aborted) heading.current?.focus() }) }
    } catch (err) {
      if (!controller.signal.aborted) { setError(message(err)); setLoading(false) }
    }
  }
  function submit(event: FormEvent) {
    event.preventDefault()
    if (open && active >= 0) { pick(suggestions[active]); return }
    void runSearch(query, mode)
  }
  function keyboard(event: KeyboardEvent<HTMLInputElement>) {
    if (event.key === 'Escape') { clearSuggestions(); return }
    if (!open) return
    if (event.key === 'ArrowDown') { event.preventDefault(); setActive(i => (i + 1) % suggestions.length) }
    if (event.key === 'ArrowUp') { event.preventDefault(); setActive(i => i <= 0 ? suggestions.length - 1 : i - 1) }
  }
  function home() {
    searchRequest.current?.abort(); detailRequest.current?.abort()
    setSubmitted(null); setResult(null); setSelected(null); setError(''); setLoading(false)
    setQuery(''); clearSuggestions()
  }
  async function showReport(hit: Hit, button: HTMLButtonElement) {
    detailRequest.current?.abort()
    const controller = new AbortController()
    detailRequest.current = controller
    lastReportButton.current = button
    setSelected(hit); setReport(null); setDetailError(''); setDetailLoading(true)
    try {
      const data = await api.detail(hit.doc_id, controller.signal)
      if (data.acn !== hit.acn) throw new Error('Report identity does not match the selected result.')
      if (!controller.signal.aborted) { setReport(data); setDetailLoading(false) }
    } catch (err) {
      if (!controller.signal.aborted) { setDetailError(message(err)); setDetailLoading(false) }
    }
  }
  function closeReport() {
    detailRequest.current?.abort(); setSelected(null); setReport(null)
    requestAnimationFrame(() => lastReportButton.current?.focus())
  }
  const pages = result ? Math.ceil(result.total / result.page_size) : 0
  return <div className="site">
    <header className="topbar">
      <button className="brand" onClick={home} aria-label="AeroTrace home"><span className="brand-glyph" aria-hidden="true"><svg viewBox="0 0 42 42" fill="none"><path d="M4 33L20 6L38 33H30L20 16L11 33Z" fill="currentColor"/><path d="M3 33H39" stroke="currentColor" strokeWidth="2"/></svg></span><span>AeroTrace<span className="brand-dot">.</span><small>AVIATION SAFETY ARCHIVE</small></span></button>
      <div className="top-right"><AddReport onSearch={value => void runSearch(value, 'exact')}/><a className="edition" href="#source">Data &amp; source <ArrowDownRight size={13}/></a><button type="button" className="health health-button" onClick={() => setHealthCheck(n => n + 1)} disabled={health === 'checking'} title="Checks API connectivity only, not index readiness"><i className={health}/>{health === 'online' ? 'API connected' : health === 'offline' ? 'API offline · retry' : 'Connecting'}</button></div>
    </header>
    <main className={submitted ? 'workspace' : 'landing'}>
      {!submitted && <div className="hero"><div className="hero-copy"><div className="kicker"><span/> THE AVIATION SAFETY RECORD</div><h1><span className="headline-line"><span>Aviation.</span></span><span className="headline-line"><em>On record.</em></span></h1><p>Explore reported incidents, operational hazards and the circumstances behind them. Search the NASA Aviation Safety Reporting System archive.</p><div className="hero-index"><span>01 — SEARCH</span><span className="index-connector" aria-hidden="true"/><span>02 — INVESTIGATE</span></div></div><FlightPlate/></div>}
      {submitted && <button className="back" onClick={home}><ArrowLeft size={15}/> Back to archive</button>}
      <section className="search-section" aria-label="Report search">
        <div className="search-top"><label htmlFor="search-input">Search the safety archive</label><div className="modes" role="group" aria-label="Search mode"><button type="button" aria-pressed={mode === 'exact'} onClick={() => setMode('exact')}>Exact</button><button type="button" aria-pressed={mode === 'semantic'} onClick={() => setMode('semantic')}>Semantic</button></div></div>
        <div className="search-container">
          <form onSubmit={submit} className="searchbox">
            <Search size={22} aria-hidden="true"/>
            <input id="search-input" ref={field} value={query} maxLength={512} autoComplete="off" placeholder="e.g. runway and engine failure" role="combobox" aria-autocomplete="list" aria-expanded={open} aria-controls="suggestions" aria-activedescendant={open && active >= 0 ? 'suggestion-' + active : undefined} onFocus={() => setFocused(true)} onBlur={() => { setFocused(false); clearSuggestions() }} onChange={e => { clearSuggestions(); setQuery(e.target.value); setFocused(true) }} onKeyDown={keyboard}/>
            {query && <button type="button" className="clear" aria-label="Clear search" onClick={() => { setQuery(''); clearSuggestions(); field.current?.focus() }}><X size={18}/></button>}
            <button className="search-submit" disabled={!query.trim()} type="submit">Search <ArrowUpRight size={19}/></button>
          </form>
          <ul id="suggestions" className="suggestions" role="listbox" hidden={!open} aria-label="Query completions">
            {suggestions.map((term, i) => <li key={term} id={'suggestion-' + i} role="option" aria-selected={i === active} onPointerDown={e => e.preventDefault()} onClick={() => pick(term)}><Search size={15}/><span>{term}</span><ArrowUpRight size={14}/></li>)}
          </ul>
        </div>
        <div className="mode-note">{mode === 'exact' ? 'Exact mode · every indexed query word must match.' : 'Semantic mode · explore related concepts when the service is available.'}</div>
      </section>
      {!submitted && <section className="topics" aria-label="Example queries"><div className="section-label">EXPLORE THE ARCHIVE</div><div className="topic-grid">{TOPICS.map((topic,i) => <button key={topic} onClick={() => void runSearch(topic, mode)}><span className="topic-number">0{i+1}</span><span className="topic-label">{topic}</span><ArrowDownRight size={18}/></button>)}</div></section>}
      {submitted && <section className="results" aria-label="Search results" aria-busy={loading}>
        <div className="results-head"><div><div className="section-label">ARCHIVE / SEARCH RESULTS</div><h2 ref={heading} tabIndex={-1}>{result ? number.format(result.total) + ' matching reports' : loading ? 'Searching archive…' : 'Search results'}</h2><p>{submitted.query} <span> / </span>{submitted.mode} mode</p></div>{result && <span className="timing">{result.elapsed_ms.toFixed(1)} ms <small>engine time</small></span>}</div>
        <div role="status" className="sr-only">{loading ? 'Searching' : result ? result.total + ' matches' : ''}</div>
        {loading && <div className="state-panel"><span className="loader"/><p>Reading the index…</p></div>}
        {error && <div className="state-panel error" role="alert"><CircleAlert size={24}/><h3>Search unavailable</h3><p>{error}</p><button className="secondary" onClick={() => void runSearch(submitted.query, submitted.mode, submitted.page)}>Retry search <ArrowRight size={15}/></button></div>}
        {result && !result.results.length && <div className="state-panel"><Search size={24}/><h3>{result.total ? 'No reports on this page' : 'No matching reports'}</h3><p>Try fewer words or a different aviation term.</p></div>}
        {result && result.results.map((hit, i) => <article className="hit" key={hit.doc_id}><div className="hit-index">{String((result.page-1)*result.page_size+i+1).padStart(2,'0')}</div><div className="hit-content"><div className="hit-meta">ACN {hit.acn || '—'} <span>/</span> {hit.date || 'Undated'} {hit.category && <><span>/</span> {hit.category}</>}</div><h3><button onClick={e => void showReport(hit,e.currentTarget)}><Mark text={hit.title} terms={hit.matched_terms}/><ArrowUpRight size={17}/></button></h3><p><Mark text={hit.snippet} terms={hit.matched_terms}/></p><div className="matched">{hit.matched_terms.map(term => <span key={term}>{term}</span>)}</div></div><div className="score" title="Internal ranking score, not a probability">{hit.score.toFixed(3)}<small>RANK SCORE</small></div></article>)}
        {result && pages > 1 && <nav className="pagination" aria-label="Result pages"><button className="secondary" disabled={result.page<=1} onClick={() => void runSearch(result.query,result.mode,result.page-1)}><ArrowLeft size={16}/> Previous</button><span>Page {result.page} of {number.format(pages)}</span><button className="secondary" disabled={result.page>=pages || result.page>=10000} onClick={() => void runSearch(result.query,result.mode,result.page+1)}>Next <ArrowRight size={16}/></button></nav>}
      </section>}
      {selected && <section className="report-panel" aria-label="Incident report"><div className="report-head"><div><div className="section-label"><FileText size={14}/> REPORT / {selected.acn}</div><h2 tabIndex={-1} ref={detailHeading}>{selected.title}</h2></div><button className="secondary" onClick={closeReport}><X size={18}/> Close</button></div>
        {detailLoading && <p role="status">Loading original report…</p>}{detailError && <p role="alert">{detailError}</p>}
        {report && <>{([['synopsis','Synopsis'],['narrative_1','Narrative'],['callback_1','Callback'],['narrative_2','Additional narrative'],['callback_2','Additional callback']] as const).map(([key,label]) => report[key] && <div className="report-text" key={key}><h3>{label}</h3><p>{report[key]}</p></div>)}{report.metadata && <details><summary>Source metadata</summary><pre>{JSON.stringify(report.metadata,null,2)}</pre></details>}</>}
      </section>}
    </main>
    <footer id="source" className="footer"><div><strong>AeroTrace.</strong><span>NASA Aviation Safety Reporting System · CS-250, NUST</span></div><div><a href="https://asrs.arc.nasa.gov/" target="_blank" rel="noreferrer">ASRS source <ArrowUpRight size={13}/></a><span>Independent academic search project. Not an official NASA service.</span></div></footer>
  </div>
}
