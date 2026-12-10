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
function FlightScene() {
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
  return <figure className="flight-scene" data-motion={paused || reduced || !visible ? 'paused' : 'playing'}>
    <div className="scene-top"><span>THE APPROACH / 01</span><div className="plate-controls"><button className="replay" type="button" onClick={() => setSequence(n => n+1)} aria-label="Replay flight scene">↻ Replay</button><button className="replay motion-control" type="button" disabled={reduced} aria-label={reduced ? 'Motion disabled by system preference' : paused ? 'Resume flight animation' : 'Pause flight animation'} onClick={() => setPaused(v=>!v)}>{paused || reduced ? <Play size={12}/> : <Pause size={12}/>} {reduced ? 'Static' : paused ? 'Resume' : 'Pause'}</button></div></div>
    <svg key={sequence} className="flight-drawing" viewBox="0 0 720 440" role="img" aria-label="Original illustrative dusk approach scene with an aircraft, drifting clouds and perspective runway; not live aviation data">
      <defs>
        <linearGradient id="sky" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#0b1726"/><stop offset=".52" stopColor="#2d4458"/><stop offset=".73" stopColor="#b07966"/><stop offset="1" stopColor="#edb38b"/></linearGradient>
        <radialGradient id="sun-halo"><stop stopColor="#ffcb9d" stopOpacity=".85"/><stop offset="1" stopColor="#ffcb9d" stopOpacity="0"/></radialGradient>
        <linearGradient id="ground" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#30404a"/><stop offset="1" stopColor="#0c1723"/></linearGradient>
        <linearGradient id="tarmac" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#60717c"/><stop offset="1" stopColor="#263746"/></linearGradient>
        <linearGradient id="jet-surface" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#f5f0e4"/><stop offset=".47" stopColor="#aebdc5"/><stop offset="1" stopColor="#405463"/></linearGradient>
        <linearGradient id="wing-surface" x1="0" y1="0" x2="0" y2="1"><stop stopColor="#e2e4df"/><stop offset="1" stopColor="#657b89"/></linearGradient>
        <radialGradient id="engine-dark"><stop stopColor="#253644"/><stop offset=".7" stopColor="#101a25"/><stop offset="1" stopColor="#647985"/></radialGradient>
        <clipPath id="scene-clip"><rect width="720" height="440"/></clipPath>
      </defs>
      <g clipPath="url(#scene-clip)">
        <rect width="720" height="440" fill="url(#sky)"/>
        <circle cx="530" cy="206" r="108" fill="url(#sun-halo)"/>
        <circle cx="530" cy="206" r="38" fill="#f5c3a0" opacity=".83"/>
        <g className="cloud-far" fill="#a8b0ba" opacity=".17">
          <path d="M-140 91Q-65 73 4 90T150 80T303 94T465 82T610 94T830 77L830 100Q660 112 520 102T260 111T-140 108Z"/>
          <path d="M-100 133Q60 111 184 139T401 127T650 143T880 121L880 143Q666 165 454 150T180 155T-100 151Z"/>
        </g>
        <g className="cloud-near" fill="#d5c5bc" opacity=".19">
          <path d="M-160 41C-60 34 -28 51 52 38S176 56 266 43S426 33 501 50L790 45L790 64Q631 75 478 69T198 70T-160 68Z"/>
          <path d="M-120 167Q40 141 169 163T386 173T580 160T865 166L865 180Q688 189 520 186T208 181T-120 190Z"/>
        </g>
        <path d="M0 230L35 216 60 220 103 197 149 215 194 204 245 222 283 211 338 232 397 217 438 221 473 205 508 216 556 201 603 217 653 195 720 219V440H0Z" fill="#394d59"/>
        <path d="M0 244L63 225 118 239 182 223 245 238 314 232 360 241 421 230 474 239 532 224 608 240 671 228 720 237V440H0Z" fill="#253745"/>
        <path d="M0 258L360 243 720 258V440H0Z" fill="url(#ground)"/>
        <g fill="none" stroke="#81929c" strokeWidth=".7" opacity=".22">
          {[0,1,2,3,4,5,6,7,8].map(i=><path key={i} d={'M360 243L'+(i*130-160)+' 440'}/>)}
          {[267,282,305,337,380,433].map(y=><path key={y} d={'M0 '+y+'H720'}/>)}
        </g>
        <path d="M346 243H374L620 440H100Z" fill="url(#tarmac)" stroke="#899ba5" strokeWidth="1"/>
        <path d="M346 243L100 440M374 243L620 440" stroke="#c4c7bf" strokeWidth="1.4" opacity=".7"/>
        <path d="M0 366L322 261M720 366L398 261" fill="none" stroke="#b6a17d" strokeWidth="1.1" opacity=".45"/>
        {[0,1,2,3,4].map(i=><g className="runway-flow" key={i} style={{animationDelay: (-i*1.5)+'s',transform:'translate(360px,243px) scale('+(1.4+i*1.4)+')'}}>
          <path d="M-3 11H3L5 23H-5Z" fill="#f5f0e3" opacity=".9"/>
          <circle cx="-26" cy="17" r="1.5" fill="#ffddaf"/><circle cx="26" cy="17" r="1.5" fill="#ffddaf"/>
          <circle cx="-26" cy="17" r="4" fill="#ffddaf" opacity=".18"/><circle cx="26" cy="17" r="4" fill="#ffddaf" opacity=".18"/>
        </g>)}
        <g fill="#e9c49e" opacity=".78">{[32,58,98,124,169,197,237,276,308,412,438,478,520,552,598,634,679].map((x,i)=><circle key={x} cx={x} cy={250+i%3*2} r="1.6"/>)}</g>
        <g className="jet-bob">
          <g className="jet-bank" strokeLinejoin="round">
            <path d="M340 189L174 151 158 134 151 135 154 166 335 216 385 216 566 166 569 135 562 134 546 151 380 189Z" fill="url(#wing-surface)" stroke="#dce1df" strokeWidth="1"/>
            <path d="M340 205L179 166M380 205L541 166" stroke="#526877" strokeWidth="1.5" fill="none"/>
            <path d="M326 193L294 180 290 182 306 208 346 216M394 193L426 180 430 182 414 208 374 216" fill="#8d9eaa"/>
            <path d="M351 198L351 133 359 113 369 134 369 198Z" fill="url(#jet-surface)" stroke="#c9d2d5" strokeWidth="1"/>
            <path d="M350 157L313 147 304 153 348 178M370 157L407 147 416 153 372 178" fill="#b1bec5" stroke="#cdd6d8" strokeWidth=".7"/>
            <ellipse cx="360" cy="210" rx="26" ry="32" fill="url(#jet-surface)" stroke="#e0e4df" strokeWidth="1.3"/>
            <path d="M340 201Q360 191 380 201" fill="none" stroke="#516877" strokeWidth="1.3"/>
            <ellipse cx="360" cy="218" rx="11" ry="14" fill="#718795" opacity=".72"/>
            {[286,434].map(x=><g key={x}><ellipse cx={x} cy="214" rx="20" ry="22" fill="url(#jet-surface)" stroke="#bbcbd0" strokeWidth="1"/><ellipse cx={x} cy="217" rx="14" ry="15" fill="url(#engine-dark)"/><circle cx={x} cy="217" r="4" fill="#687f8d"/></g>)}
            <circle cx="155" cy="163" r="3" fill="#ef9674"/><circle cx="565" cy="163" r="3" fill="#d1e8e7"/>
            <circle className="jet-beacon" cx="360" cy="180" r="3" fill="#ffb28e"/>
          </g>
        </g>
        <g stroke="#e9e3d8" strokeWidth=".65" opacity=".55" fill="none"><path d="M23 42V23H42M678 23H697V42M23 398V417H42M678 417H697V398"/><path d="M350 62H370M360 52V72"/><path d="M26 244H64M656 244H694"/></g>
        <g fontFamily="monospace" fontSize="10" fill="#f1e5d5" letterSpacing="1.4"><text x="28" y="34">VISUAL STUDY</text><text x="692" y="34" textAnchor="end">HORIZON / 01</text><text x="28" y="406">PERSPECTIVE APPROACH</text><text x="692" y="406" textAnchor="end">ILLUSTRATION</text></g>
      </g>
    </svg>
    <figcaption><span>01 / <b>Into the approach</b></span><span>Illustrative scene · not flight telemetry</span></figcaption>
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
      <button className="brand" onClick={home} aria-label="AeroTrace home"><span className="brand-glyph" aria-hidden="true"><svg viewBox="0 0 48 48" fill="none"><path d="M3 35L20 5L27 17L23 24L20 18L10 35Z" fill="currentColor"/><path d="M20 35L32 13H45L41 20H36L28 35Z" fill="currentColor"/><path d="M5 41C16 41 24 35 31 30L43 21" stroke="#a83b24" strokeWidth="3" strokeLinecap="round"/><circle cx="43" cy="21" r="2.4" fill="#a83b24"/></svg></span><span>AeroTrace<span className="brand-dot">.</span><small>AVIATION SAFETY ARCHIVE</small></span></button>
      <div className="top-right"><AddReport onSearch={value => void runSearch(value, 'exact')}/><a className="edition" href="#source">Data &amp; source <ArrowDownRight size={13}/></a><button type="button" className="health health-button" onClick={() => setHealthCheck(n => n + 1)} disabled={health === 'checking'} title="Checks API connectivity only, not index readiness"><i className={health}/>{health === 'online' ? 'API connected' : health === 'offline' ? 'API offline · retry' : 'Connecting'}</button></div>
    </header>
    <main className={submitted ? 'workspace' : 'landing'}>
      {!submitted && <div className="hero"><div className="hero-copy"><div className="kicker"><span/> THE AVIATION SAFETY RECORD</div><h1><span className="headline-line"><span>Aviation.</span></span><span className="headline-line"><em>On record.</em></span></h1><p>Look beyond the flight path. Explore the human decisions, hazards and events documented in the NASA Aviation Safety Reporting System.</p><div className="hero-index"><span>01 — SEARCH</span><span className="index-connector" aria-hidden="true"/><span>02 — INVESTIGATE</span></div></div><FlightScene/></div>}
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
