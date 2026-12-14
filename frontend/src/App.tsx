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
  return <figure className="flight-plate cloud-film" data-motion={paused || reduced || !visible ? 'paused' : 'playing'}>
    <div className="plate-top"><span>THE FLIGHT SERIES — 01</span><div className="plate-controls"><button className="replay" type="button" onClick={() => setSequence(n => n + 1)} aria-label="Replay flight scene"><span className="replay-symbol" aria-hidden="true">↻</span> Replay</button><button className="replay motion-control" type="button" disabled={reduced} aria-label={reduced ? 'Motion disabled by system preference' : paused ? 'Resume flight animation' : 'Pause flight animation'} onClick={() => setPaused(value => !value)}>{paused || reduced ? <Play size={12}/> : <Pause size={12}/>} {reduced ? 'Static' : paused ? 'Resume' : 'Pause'}</button></div></div>
    <div className="film-frame">
      <svg key={sequence} className="flight-drawing" viewBox="0 0 640 430" role="img" aria-label="Original illustration of a passenger aircraft flying above layered clouds at dusk, not live flight data">
        <defs>
          <linearGradient id="film-sky" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#14283d"/><stop offset=".46" stopColor="#4d7087"/><stop offset=".76" stopColor="#d6a38d"/><stop offset="1" stopColor="#e9bd9f"/></linearGradient>
          <radialGradient id="film-glow"><stop stopColor="#f5d5af" stopOpacity=".77"/><stop offset="1" stopColor="#e6a58f" stopOpacity="0"/></radialGradient>
          <linearGradient id="film-cloud-back" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#cfb7b2"/><stop offset="1" stopColor="#738496"/></linearGradient>
          <linearGradient id="film-cloud-mid" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#f1ddd0"/><stop offset=".5" stopColor="#9bafbb"/><stop offset="1" stopColor="#536b80"/></linearGradient>
          <linearGradient id="film-cloud-near" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#b1bdc4"/><stop offset="1" stopColor="#3b5368"/></linearGradient>
          <linearGradient id="film-fuselage" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#fff8e9"/><stop offset=".43" stopColor="#e5e9e7"/><stop offset=".76" stopColor="#a4b6c4"/><stop offset="1" stopColor="#627b91"/></linearGradient>
          <linearGradient id="film-wing" x1="0" y1="0" x2=".7" y2="1"><stop stopColor="#dae4e5"/><stop offset="1" stopColor="#6b849b"/></linearGradient>
          <clipPath id="film-clip"><rect width="640" height="430"/></clipPath>
          <g id="far-bank"><path d="M0 273Q23 254 55 264Q73 237 110 249Q141 209 195 239Q218 217 262 242Q298 224 330 253Q358 238 390 252Q419 220 460 246Q486 235 516 257Q551 225 586 252Q618 246 640 273V430H0Z" fill="url(#film-cloud-back)"/></g>
          <g id="mid-bank"><path d="M0 325Q36 300 74 318Q93 286 133 301Q165 261 214 297Q249 275 286 312Q313 293 353 315Q394 268 445 304Q478 281 514 317Q554 286 595 311Q620 306 640 325V430H0Z" fill="url(#film-cloud-mid)"/><path d="M0 325Q36 300 74 318Q93 286 133 301Q165 261 214 297Q249 275 286 312Q313 293 353 315Q394 268 445 304Q478 281 514 317Q554 286 595 311Q620 306 640 325" fill="none" stroke="#f1ddd0" strokeOpacity=".55" strokeWidth="1.5"/></g>
          <g id="near-bank"><path d="M0 386Q24 355 68 372Q104 332 153 365Q187 350 226 383Q271 340 322 370Q366 346 411 378Q458 334 502 367Q541 350 579 375Q614 360 640 386V430H0Z" fill="url(#film-cloud-near)"/></g>
        </defs>
        <g clipPath="url(#film-clip)">
          <rect width="640" height="430" fill="url(#film-sky)"/>
          <ellipse className="horizon-light" cx="489" cy="222" rx="224" ry="174" fill="url(#film-glow)"/>
          <circle cx="492" cy="219" r="43" fill="#f5d5b1" opacity=".89"/>
          <g className="high-clouds" fill="none" stroke="#e9d9d0" strokeLinecap="round">
            <path d="M-25 86Q56 63 153 79T318 84M42 117Q128 99 228 114M370 62Q479 46 612 67M420 104Q526 91 659 105" strokeWidth="2" opacity=".37"/>
            <path d="M-20 91Q93 78 184 93M360 68Q479 56 570 71M170 146Q273 132 369 145" strokeWidth=".7" opacity=".42"/>
          </g>
          <g className="cloud-bank cloud-far"><use href="#far-bank"/><use href="#far-bank" x="640"/></g>
          <g className="cloud-bank cloud-mid"><use href="#mid-bank"/><use href="#mid-bank" x="640"/></g><g className="atmosphere" fill="none" stroke="#efcfc1" strokeLinecap="round" opacity=".25"><path d="M-20 282Q131 256 294 278T660 261" strokeWidth="9"/><path d="M-20 294Q165 279 342 294T660 276" strokeWidth="3"/></g>
          <g className="film-contrails" strokeLinecap="round" fill="none">
            <path d="M-65 220Q27 219 120 204" stroke="#f4ddd0" strokeWidth="2.2" opacity=".26"/>
            <path d="M-65 236Q32 237 148 219" stroke="#e7edf0" strokeWidth="1.4" opacity=".38"/>
          </g>
          <g className="cruise-aircraft">
            <image className="airframe-art" href="/aircraft.svg" x="68" y="60" width="504" height="258" preserveAspectRatio="xMidYMid meet"/>
          </g>
          <g className="cloud-bank cloud-near"><use href="#near-bank"/><use href="#near-bank" x="640"/></g>
          <path d="M18 18H50M18 18V50M622 18H590M622 18V50M18 412H50M18 412V380M622 412H590M622 412V380" stroke="#fff6e8" strokeOpacity=".65" fill="none" strokeWidth=".9"/>
          <g fill="#fff6e8" fontFamily="monospace" fontSize="10" letterSpacing="1.7"><text x="30" y="37">ABOVE THE CLOUDS</text><text x="610" y="37" textAnchor="end">01 / ILLUSTRATION</text></g>
          <g className="film-caption" fill="#f9f0e2"><text x="30" y="400" fontFamily="Georgia,serif" fontStyle="italic" fontSize="26">A sky full of stories.</text></g>
        </g>
      </svg>
    </div>
    <div className="recorder-strip" aria-hidden="true"><span>RECORDER / TRACE STUDY</span><svg viewBox="0 0 264 22" preserveAspectRatio="none"><defs><clipPath id="trace-clip"><rect width="264" height="22"/></clipPath><g id="trace-pattern"><path d="M0 15H26L32 9H44L52 15H76L83 4H92L104 18H118L126 11H151L158 15H177L185 7H197L205 15H227L233 11H244L250 15H264" fill="none" stroke="#e5a185" strokeWidth="1.25" strokeLinejoin="round"/></g></defs><path d="M0 6H264M0 15H264" stroke="#496170" strokeWidth=".6" strokeDasharray="2 4"/><g clipPath="url(#trace-clip)"><g className="recorder-trace"><use href="#trace-pattern"/><use href="#trace-pattern" x="264"/></g></g></svg><span>ILLUSTRATIVE SIGNAL</span></div>
    <figcaption className="film-credit"><span>VOL. 01 <b>Above the clouds</b></span><span>Illustration · not live flight data</span></figcaption>
  </figure>
}

export default function App() {
  const [query, setQuery] = useState('')
  const [mode, setMode] = useState<Mode>('exact')
  const [health, setHealth] = useState<'checking'|'online'|'offline'|'ready'|'not-ready'>('checking')
  const [healthCheck, setHealthCheck] = useState(0)
  const [submissionEnabled, setSubmissionEnabled] = useState(false)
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
    api.healthDetails(controller.signal).then(({state, reportSubmissionEnabled}) => { if (!controller.signal.aborted) { setHealth(state === 'connected' ? 'online' : state); setSubmissionEnabled(reportSubmissionEnabled && state === 'ready') } }).catch(() => {
      if (!controller.signal.aborted) { setHealth('offline'); setSubmissionEnabled(false) }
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
      if (!controller.signal.aborted) { setError(err instanceof api.ApiError && (err.status === 404 || err.status === 503) ? 'The search service is not ready or connected. No search was completed; this is not a zero-result response.' : message(err)); setLoading(false) }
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
      <button className="brand" onClick={home} aria-label="AeroTrace home"><span className="brand-glyph" aria-hidden="true"><img src="/recorder-mark.svg" alt="" width="84" height="64"/></span><span className="brand-name"><img className="brand-wordmark" src="/aerotrace-wordmark.svg" alt="" width="211" height="36"/><small>AVIATION SAFETY ARCHIVE</small></span></button>
      <div className="top-right"><AddReport readOnly={import.meta.env.VITE_PUBLIC_READ_ONLY === '1'} onSearch={value => void runSearch(value, 'exact')}/><a className="edition" href="#source">Data &amp; source <ArrowDownRight size={13}/></a><button type="button" className="health health-button" onClick={() => setHealthCheck(n => n + 1)} disabled={health === 'checking'} title="Checks API connectivity and index readiness"><i className={health === 'ready' ? 'online' : health === 'not-ready' ? 'offline' : health}/>{health === 'ready' ? 'Archive ready' : health === 'not-ready' ? 'Index not ready · retry' : health === 'online' ? 'API connected' : health === 'offline' ? 'API offline · retry' : 'Connecting'}</button></div>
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
        {result && result.results.map((hit, i) => <article className="hit" key={hit.doc_id}><div className="hit-index">{String((result.page-1)*result.page_size+i+1).padStart(2,'0')}</div><div className="hit-content"><div className="hit-meta">ACN {hit.acn || '—'} <span>/</span> {hit.date || 'Undated'} {hit.category && <><span>/</span> {hit.category}</>}</div><h3><button onClick={e => void showReport(hit,e.currentTarget)}><Mark text={hit.title} terms={[...new Set([...hit.matched_terms, ...(hit.expanded_terms ?? [])])]}/><ArrowUpRight size={17}/></button></h3><p><Mark text={hit.snippet} terms={[...new Set([...hit.matched_terms, ...(hit.expanded_terms ?? [])])]}/></p><div className="matched">{hit.matched_terms.map(term => <span key={term}>{result.mode === 'semantic' ? 'Concept: ' : ''}{term}</span>)}{(hit.expanded_terms ?? []).map(term => <span key={'related-' + term} className="related-term">Related: {term}</span>)}</div></div><div className="score" title="Internal ranking score, not a probability">{hit.score.toFixed(3)}<small>RANK SCORE</small></div></article>)}
        {result && pages > 1 && <nav className="pagination" aria-label="Result pages"><button className="secondary" disabled={result.page<=1} onClick={() => void runSearch(result.query,result.mode,result.page-1)}><ArrowLeft size={16}/> Previous</button><span>Page {result.page} of {number.format(pages)}</span><button className="secondary" disabled={result.page>=pages || result.page>=10000} onClick={() => void runSearch(result.query,result.mode,result.page+1)}>Next <ArrowRight size={16}/></button></nav>}
      </section>}
      {selected && <section className="report-panel" aria-label="Incident report"><div className="report-head"><div><div className="section-label"><FileText size={14}/> REPORT / {selected.acn}</div><h2 tabIndex={-1} ref={detailHeading}>{selected.title}</h2></div><button className="secondary report-close" onClick={closeReport}><X size={18}/> Close</button></div>
        {detailLoading && <p role="status">Loading original report…</p>}{detailError && <p role="alert">{detailError}</p>}
        {report && <>{([['synopsis','Synopsis'],['narrative_1','Narrative'],['callback_1','Callback'],['narrative_2','Additional narrative'],['callback_2','Additional callback']] as const).map(([key,label]) => report[key] && <div className="report-text" key={key}><h3>{label}</h3><p>{report[key]}</p></div>)}{report.metadata && <details><summary>Source metadata</summary><pre>{JSON.stringify(report.metadata,null,2)}</pre></details>}</>}
      </section>}
    </main>
    <footer id="source" className="footer"><div><strong>AeroTrace.</strong><span>NASA Aviation Safety Reporting System · CS-250, NUST</span></div><div><a href="https://asrs.arc.nasa.gov/" target="_blank" rel="noreferrer">ASRS source <ArrowUpRight size={13}/></a><span>Independent academic search project. Not an official NASA service.</span></div></footer>
  </div>
}
