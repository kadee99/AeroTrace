import { useEffect, useRef, useState, type FormEvent } from 'react'
import { ArrowRight, CheckCircle2, CircleAlert, FileText, Upload, X } from 'lucide-react'
import * as api from './api'
import type { Job } from './api'

type InputMode = 'manual' | 'file'
const describe = (err: unknown) => err instanceof Error ? err.message : 'Request failed.'
const pending = (job: Job | null) => job?.status === 'queued' || job?.status === 'running'

export default function AddReport({ onSearch, readOnly = false }: { onSearch: (query: string) => void; readOnly?: boolean }) {
  const dialog = useRef<HTMLDialogElement>(null)
  const trigger = useRef<HTMLButtonElement>(null)
  const controller = useRef<AbortController | null>(null)
  const [open, setOpen] = useState(false)
  const [mode, setMode] = useState<InputMode>('manual')
  const [synopsis, setSynopsis] = useState('')
  const [narrative, setNarrative] = useState('')
  const [date, setDate] = useState('')
  const [category, setCategory] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [busy, setBusy] = useState(false)
  const [job, setJob] = useState<Job | null>(null)
  const [error, setError] = useState('')
  const [uncertain, setUncertain] = useState(false)
  const [pollPaused, setPollPaused] = useState(false)
  const [refresh, setRefresh] = useState(0)
  const [hint, setHint] = useState('')
  const [accessMode, setAccessMode] = useState<api.SubmissionMode>('read-only')
  const [accessCode, setAccessCode] = useState('')
  const [session, setSession] = useState<{token:string; expires_in:number}|null>(null)
  const [accessBusy, setAccessBusy] = useState(false)
  const [accessError, setAccessError] = useState('')
  const codeRequired = readOnly && accessMode === 'code'
  const blocked = readOnly && !codeRequired
  const needsUnlock = codeRequired && !session
  const jobPending = pending(job)

  useEffect(() => {
    if (!readOnly) return
    const abort = new AbortController()
    api.submissionMode(abort.signal).then(mode => {
      if (!abort.signal.aborted) setAccessMode(mode === 'code' ? 'code' : 'read-only')
    }).catch(() => {})
    return () => abort.abort()
  }, [readOnly])
  useEffect(() => {
    if (!session) return
    const timer = window.setTimeout(() => setSession(null), session.expires_in * 1000)
    return () => window.clearTimeout(timer)
  }, [session])
  async function unlock(event: FormEvent) {
    event.preventDefault()
    if (accessBusy || controller.current || !codeRequired) return
    const abort = new AbortController()
    controller.current = abort
    setAccessBusy(true); setAccessError('')
    try {
      const value = await api.unlockSubmission(accessCode, abort.signal)
      if (!abort.signal.aborted) {
        setSession(value); setAccessCode(''); setPollPaused(false)
      }
    } catch (err) {
      if (!abort.signal.aborted) setAccessError(describe(err))
    } finally {
      if (controller.current === abort) controller.current = null
      if (!abort.signal.aborted) setAccessBusy(false)
    }
  }
  const locked = busy || jobPending || uncertain

  useEffect(() => {
    if (open && !dialog.current?.open) dialog.current?.showModal()
    if (!open && dialog.current?.open) dialog.current.close()
  }, [open])
  useEffect(() => () => controller.current?.abort(), [])
  useEffect(() => {
    if (!job || !pending(job) || pollPaused || blocked || needsUnlock) return
    const id = job.job_id
    const abort = new AbortController()
    let timer: number | undefined
    let stopped = false
    const started = Date.now()
    async function poll() {
      try {
        const next = await api.getJob(id, abort.signal, session?.token)
        if (stopped) return
        setJob(next); setError('')
        if (pending(next)) {
          if (Date.now() - started >= 75000) {
            setPollPaused(true)
            setError('Still waiting for the server. Check status again; do not upload another copy.')
          } else timer = window.setTimeout(poll, 1000)
        }
      } catch (err) {
        if (!stopped) { setError(describe(err) + ' The original job may still be running.'); setPollPaused(true); if (codeRequired && err instanceof api.ApiError && err.status === 403) setSession(null) }
      }
    }
    timer = window.setTimeout(poll, 900)
    return () => { stopped = true; abort.abort(); window.clearTimeout(timer) }
  }, [job?.job_id, jobPending, pollPaused, refresh, blocked, needsUnlock, codeRequired, session])

  function close() {
    setOpen(false)
    requestAnimationFrame(() => trigger.current?.focus())
  }
  function reset() {
    if (busy || pending(job)) return
    setJob(null); setError(''); setUncertain(false); setPollPaused(false)
    setSynopsis(''); setNarrative(''); setDate(''); setCategory(''); setFile(null); setHint('')
  }
  async function submit(event: FormEvent) {
    event.preventDefault()
    if (blocked || needsUnlock || locked || job || controller.current) return
    if (mode === 'manual' && (!synopsis.trim() || !narrative.trim())) {
      setError('Enter a synopsis and a meaningful narrative.'); return
    }
    if (mode === 'file' && (!file || !/\.(json|txt)$/i.test(file.name) || file.size === 0 || file.size > api.MAX_UPLOAD_BYTES)) {
      setError('Choose a nonempty JSON or TXT file no larger than 1 MiB.'); return
    }
    const abort = new AbortController()
    controller.current = abort
    setBusy(true); setError(''); setHint(mode === 'manual' ? synopsis.trim().slice(0, 100) : '')
    try {
      const result = mode === 'manual'
        ? await api.submitManual({synopsis:synopsis.trim(), narrative:narrative.trim(),
            date:date || null, category:category.trim() || null}, abort.signal, session?.token)
        : await api.uploadReport(file!,abort.signal,session?.token)
      if (!abort.signal.aborted) { setJob(result); setPollPaused(false) }
    } catch (err) {
      if (!abort.signal.aborted) {
        setError(describe(err));
        if (codeRequired && err instanceof api.ApiError && err.status === 403) { setSession(null); setAccessError('Your access expired or was revoked. Unlock again.'); }
        else setUncertain(true)
      }
    } finally {
      if (controller.current === abort) controller.current = null
      if (!abort.signal.aborted) setBusy(false)
    }
  }
  const statusLabel = job?.status === 'succeeded' ? 'Indexed successfully'
    : job?.status === 'failed' ? 'Indexing failed' : job?.status === 'running' ? 'Indexing report' : 'Waiting in queue'

  return <>
    <button ref={trigger} className="add-trigger" type="button" onClick={() => setOpen(true)}>
      <span aria-hidden="true">{blocked ? "ⓘ" : "+"}</span> {blocked ? "Read-only demo" : "Add report"}
      {pending(job) && <i className="job-indicator" aria-label="Indexing in progress"/>}
    </button>
    <dialog ref={dialog} className="add-dialog" aria-labelledby="add-title" onCancel={e => {e.preventDefault();close()}}>
      <div className="add-heading"><div><div className="section-label">ARCHIVE / CONTRIBUTION</div>
        <h2 id="add-title">{blocked ? "Public archive." : "Add a report."}</h2><p>{blocked ? "Explore the full search archive online." : "Index new content in the search archive."}</p></div>
        <button type="button" className="secondary" onClick={close} aria-label="Close add report"><X size={19}/></button>
      </div>
      {blocked ? <><p className="add-notice">This public deployment is read-only to protect the archive. Manual entry, JSON and TXT indexing are available in the local project demonstration, including persistent additions after restart.</p><div className="add-actions"><button type="button" className="secondary" onClick={close}>Return to archive</button></div></> : needsUnlock ? <form className="add-form" onSubmit={unlock}><p className="add-notice">Search is public. Report contributions require the private access code shared by the project team.</p><fieldset disabled={accessBusy}><label>Contributor access code<input type="password" autoComplete="off" value={accessCode} onChange={e=>setAccessCode(e.target.value)} required maxLength={128}/></label></fieldset>{accessError && <p role="alert" className="add-error">{accessError}</p>}<div className="add-actions"><button type="submit" className="search-submit" disabled={accessBusy}>{accessBusy ? "Checking…" : "Unlock report submission"}<ArrowRight size={18}/></button></div></form> : !job && <>
        <div className="add-modes" role="group" aria-label="Report input format">
          <button type="button" aria-pressed={mode==='manual'} disabled={locked} onClick={() => {setMode('manual');setError('')}}><FileText size={18}/> Manual entry</button>
          <button type="button" aria-pressed={mode==='file'} disabled={locked} onClick={() => {setMode('file');setError('')}}><Upload size={18}/> JSON / TXT file</button>
        </div>
        <form className="add-form" onSubmit={submit}>
          <fieldset disabled={locked}>
            {mode === 'manual' ? <>
              <label>Synopsis<input value={synopsis} onChange={e=>setSynopsis(e.target.value)} maxLength={300} required placeholder="Short description of the incident"/></label>
              <label>Narrative<textarea value={narrative} onChange={e=>setNarrative(e.target.value)} required maxLength={20000} rows={5} placeholder="Describe the event and relevant circumstances."/></label>
              <div className="add-fields"><label>Incident month (optional)<input type="month" min="1976-01" max="2100-12" value={date} onChange={e=>setDate(e.target.value)}/></label>
              <label>Category (optional)<input value={category} maxLength={120} onChange={e=>setCategory(e.target.value)} placeholder="e.g. Weather"/></label></div>
            </> : <div className="file-area"><Upload size={28}/><label>Choose a report file<input type="file" accept=".json,.txt,application/json,text/plain" onChange={e=>setFile(e.target.files?.[0]??null)} required/></label><p>Original ASRS JSON record or UTF-8 plain text. Maximum 1 MiB.</p></div>}
          </fieldset>
          <p className="add-notice">Only submit non-sensitive material you are authorized to share. Contributed reports are not official NASA reports.</p>
          {error && <p className="add-error" role="alert"><CircleAlert size={17}/>{error}</p>}
          {uncertain && <p className="add-notice">No job receipt was confirmed. Check the original request with the archive operator before trying again.</p>}
          <div className="add-actions">
            {uncertain ? <button type="button" className="secondary" onClick={reset}>Clear after checking</button> : <button className="search-submit" type="submit" disabled={locked}>{busy?'Submitting…':'Submit for indexing'}<ArrowRight size={18}/></button>}
          </div>
        </form>
      </>}
      {!blocked && !needsUnlock && job && <div className="job-card" role="status">
        <div className="section-label">INDEXING JOB</div>
        <h3>{job.status==='succeeded'?<CheckCircle2 size={23}/>:job.status==='failed'?<CircleAlert size={23}/>:<span className="loader"/>}{statusLabel}</h3>
        <div className="job-steps" aria-label="Indexing stages">
          <span className="done">01 / Received</span><span className={job.status!=='queued'?'done':''}>02 / Indexing</span><span className={job.status==='succeeded'?'done':''}>03 / Searchable</span>
        </div>
        <p className="job-id">Job: {job.job_id}</p>
        {job.status==='succeeded' && <p>Server confirmed document {job.doc_id} is indexed.</p>}
        {job.status==='failed' && <p>{job.error || 'The server reported a failed indexing job.'}</p>}
        {pending(job) && <p>You may close this panel to continue browsing and check back while indexing runs.</p>}
        {error && <p className="add-error" role="alert">{error}</p>}
        <div className="add-actions">
          {pending(job) && pollPaused && <button className="secondary" onClick={()=>{setPollPaused(false);setRefresh(n=>n+1)}}>Check job status</button>}
          {!pending(job) && <button className="secondary" onClick={reset}>Add another report</button>}
          {job.status==='succeeded' && hint && <button className="search-submit" onClick={()=>{setOpen(false);onSearch(hint)}}>Search the archive<ArrowRight size={18}/></button>}
          {job.status==='succeeded' && !hint && <button className="secondary" onClick={close}>Return to archive</button>}
        </div>
      </div>}
    </dialog>
  </>
}
