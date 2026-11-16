import { useEffect, useState, type FormEvent } from 'react'
import { ArrowUpRight, Radar, Search, ShieldCheck } from 'lucide-react'

export default function App() {
  const [query, setQuery] = useState('')
  const [api, setApi] = useState('checking')
  const [notice, setNotice] = useState('')
  useEffect(() => {
    const controller = new AbortController()
    fetch('/api/health', { signal: controller.signal })
      .then(response => { if (!response.ok) throw Error('offline'); setApi('API online · search index pending') })
      .catch(() => { if (!controller.signal.aborted) setApi('API not running locally') })
    return () => controller.abort()
  }, [])
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (query.trim()) setNotice('Design preview only — search is not implemented yet. Indexing and query endpoints are the next milestones.')
  }
  return <div className="site">
    <div className="rings" aria-hidden="true"/>
    <header><div className="brand"><span className="logo"><Radar size={23}/></span>AERO<span>TRACE</span></div><div className="preview">CS-250 · DEVELOPMENT PREVIEW</div></header>
    <main>
      <div className="eyebrow">◈ AVIATION INTELLIGENCE / INCIDENT DISCOVERY</div>
      <h1>Every incident<br/><em>tells a story.</em></h1>
      <p>Discover aviation safety reports with precision, context, and a distinctly intelligent search experience.</p>
      <form className="searchbox" onSubmit={submit}>
        <Search size={21} aria-hidden="true"/>
        <input aria-label="Search aviation safety reports" placeholder="Search incidents, aircraft, or flight conditions..." value={query} onChange={e => setQuery(e.target.value)}/>
        <button type="submit">Explore <ArrowUpRight size={18}/></button>
      </form>
      {notice && <p className="notice" role="status">{notice}</p>}
      <div className="examples"><span>EXPLORE BY TOPIC</span>{['Runway incursion','Engine failure','Approach deviation'].map(s=><button type="button" key={s} onClick={()=>{setQuery(s);setNotice('')}}>{s}</button>)}</div>
    </main>
    <footer><span><ShieldCheck size={16}/> NASA ASRS · 47,723 reports audited before preprocessing</span><span>STATUS: {api}</span></footer>
  </div>
}
