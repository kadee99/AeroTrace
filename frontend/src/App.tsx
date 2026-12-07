import { useEffect, useRef, useState, type FormEvent, type KeyboardEvent } from 'react'
import { ArrowDownRight, ArrowLeft, ArrowRight, ArrowUpRight, CircleAlert, FileText, Search, X } from 'lucide-react'
import * as api from './api'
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
function RadarArt() {
  return <svg className="radar-art" viewBox="0 0 560 500" aria-hidden="true">
    <defs>
      <pattern id="grid" width="28" height="28" patternUnits="userSpaceOnUse"><path d="M28 0H0V28" fill="none" stroke="currentColor" strokeOpacity=".09"/></pattern>
      <linearGradient id="sector" x1="0" y1="1" x2="1" y2="0"><stop stopColor="#c5f36b" stopOpacity="0"/><stop offset="1" stopColor="#c5f36b" stopOpacity=".16"/></linearGradient>
    </defs>
    <rect x="30" y="20" width="500" height="460" fill="url(#grid)"/>
    <g transform="translate(280 250)" fill="none" stroke="currentColor">
      {[48, 96, 144, 192].map(r => <circle key={r} r={r} strokeOpacity=".27" strokeDasharray={r === 192 ? '3 5' : undefined}/>)}
      <path d="M-213 0H213M0-213V213M-136-136L136 136M-136 136L136-136" strokeOpacity=".22"/>
      <path d="M0 0L0-192A192 192 0 0 1 167-95Z" fill="url(#sector)" stroke="none"/>
      <path d="M0 0L167-95" stroke="#c5f36b" strokeOpacity=".9"/>
      <path d="M-170 124L-106 60L-64 73L22-22L109-58L152-121" stroke="#c5f36b" strokeOpacity=".72" strokeDasharray="4 6"/>
      {[[-106,60],[-64,73],[22,-22],[109,-58],[152,-121]].map(([x,y]) => <g key={x}><circle cx={x} cy={y} r="9" stroke="#c5f36b" strokeOpacity=".45"/><circle cx={x} cy={y} r="3" fill="#c5f36b" stroke="none"/></g>)}
      <circle r="4" fill="currentColor"/>
    </g>
    <g fill="currentColor" fontSize="10" fontFamily="monospace" letterSpacing="1.5" opacity=".72"><text x="38" y="36">AEROTRACE / SEARCH GRID</text><text x="38" y="472">ILLUSTRATIVE RADAR</text><text x="473" y="472">01—04</text><text x="290" y="47">N</text><text x="484" y="245">E</text></g>
  </svg>
}

export default function App() {
  const [query, setQuery] = useState('')
  const [mode, setMode] = useState<Mode>('exact')
  const [health, setHealth] = useState<'checking'|'online'|'offline'>('checking')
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
    api.health(controller.signal).then(() => setHealth('online')).catch(() => {
      if (!controller.signal.aborted) setHealth('offline')
    })
    return () => { controller.abort(); searchRequest.current?.abort(); detailRequest.current?.abort() }
  }, [])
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
  }, [prefix, focused])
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
      if (!controller.signal.aborted) { setResult(data); setLoading(false); requestAnimationFrame(() => heading.current?.focus()) }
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
      <button className="brand" onClick={home} aria-label="AeroTrace home"><span className="brand-glyph" aria-hidden="true"><span/><span/><span/></span><span>AERO<span className="accent">TRACE</span><small>AVIATION SAFETY INDEX</small></span></button>
      <div className="top-right"><span className="edition">RESEARCH / 01</span><span className="health"><i className={health}/>{health === 'online' ? 'API connected' : health === 'offline' ? 'API offline' : 'Connecting'}</span></div>
    </header>
    <main className={submitted ? 'workspace' : 'landing'}>
      {!submitted && <div className="hero"><div className="hero-copy"><div className="kicker"><span/> NASA ASRS / INCIDENT DISCOVERY</div><h1>Every incident<br/>leaves a <em>trace.</em></h1><p>Search aviation safety narratives. Follow the evidence, find related events, and explore the details behind each report.</p></div><RadarArt/></div>}
      {submitted && <button className="back" onClick={home}><ArrowLeft size={15}/> Discovery home</button>}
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
      {!submitted && <section className="topics" aria-label="Example queries"><div className="section-label">01 / START EXPLORING</div><div className="topic-grid">{TOPICS.map((topic,i) => <button key={topic} onClick={() => void runSearch(topic, mode)}><span className="topic-number">0{i+1}</span><span>{topic}</span><ArrowDownRight size={18}/></button>)}</div></section>}
      {submitted && <section className="results" aria-label="Search results" aria-busy={loading}>
        <div className="results-head"><div><div className="section-label">02 / SEARCH RESULTS</div><h2 ref={heading} tabIndex={-1}>{result ? number.format(result.total) + ' matching reports' : loading ? 'Searching archive…' : 'Search results'}</h2><p>{submitted.query} <span> / </span>{submitted.mode} mode</p></div>{result && <span className="timing">{result.elapsed_ms.toFixed(1)} ms <small>engine time</small></span>}</div>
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
    <footer className="footer"><span>NASA Aviation Safety Reporting System <span className="slash">/</span> CS-250 · NUST</span><span>FILE-BASED SEARCH <span className="slash">/</span> AEROTRACE</span></footer>
  </div>
}
