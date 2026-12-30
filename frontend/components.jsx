import React, {useState, useEffect, useRef} from 'react'
import {ArrowUpRight, ArrowRight, BarChart3, BookOpen, Bookmark, BriefcaseBusiness,
  Check, CheckCheck, ChevronRight, ChevronDown, Copy, ExternalLink, FileText, Frown,
  GraduationCap, Layers, LocateFixed, MapPin, Meh, Paperclip, ShieldCheck, Smile,
  Sparkles, UploadCloud, X, Search, CircleCheck, CircleDashed, Coins, CalendarDays, RefreshCw} from 'lucide-react'

export function IconButton({label, children, className='', ...props}) {
  return <button type="button" aria-label={label} title={label} className={'icon-btn '+className} {...props}>{children}</button>
}

export function Modal({title, onClose, children}) {
  const ref=useRef(null)
  useEffect(()=>{ref.current.showModal(); return ()=>ref.current?.close()},[])
  return <dialog ref={ref} onCancel={onClose} aria-label={title}
    onMouseDown={e=>{if(e.target===ref.current)onClose()}}>
    <div className="dialog-in">
      <div className="row"><h2>{title}</h2><IconButton label="Close" onClick={onClose}><X/></IconButton></div>
      {children}
    </div>
  </dialog>
}

export function Welcome({send, upload, searchJobs}) {
  return <section className="welcome">
    <img className="mascot" src="/assistant.svg" alt=""/>
    <h1>How can I help today?</h1>
    <p>Explore Alumnx programs, review your résumé, or find your next role.</p>
    <div className="actions">
      {[
        [GraduationCap,'Explore programs','Courses, fees & dates',()=>send('What programs does Alumnx offer?')],
        [FileText,'Review résumé','Skills & experience',upload],
        [BriefcaseBusiness,'Find jobs','Search Alumnx Jobs',searchJobs]
      ].map(([Icon,title,desc,action])=><button className="action" key={title} onClick={action}>
        <span className="row"><i className="tile"><Icon size={22}/></i><ArrowUpRight size={17}/></span>
        <b>{title}</b><span>{desc}</span>
      </button>)}
    </div>
    <button className="hunt" onClick={()=>send('Tell me about the FDE Talent Hunt')}>
      <Sparkles size={16}/> What is the FDE Talent Hunt? <ArrowRight size={15}/>
    </button>
  </section>
}

export function JobsForm({profile, onSubmit, initial={}}) {
  const [match, setMatch]=useState(Boolean(profile && initial.byProfile))
  const [query,setQuery]=useState(initial.query || '')
  const [city,setCity]=useState(initial.location || '')
  return <form className="fields" onSubmit={e=>{
    e.preventDefault()
    if (!match && !query.trim()) return
    const text=(match?'Find jobs matching my résumé':'Find '+query.trim()+' jobs')+(city.trim()?' in '+city.trim():'')
    onSubmit(text,{mode:match?'match':'keyword',query:match?'':query.trim(),location:city.trim()})
  }}>
    <p>Search current openings on Alumnx Jobs.</p>
    {profile && <div className="choose">
      <button type="button" aria-pressed={!match} onClick={()=>setMatch(false)}>By keyword</button>
      <button type="button" aria-pressed={match} onClick={()=>setMatch(true)}>By résumé</button>
    </div>}
    {match ? <p className="note">Only the skills, experience, roles and education from this chat’s latest résumé will be shared with Alumnx Jobs.</p>
      : <label>Role or skill<input autoFocus maxLength="110" required placeholder="e.g. AI Engineer" value={query} onChange={e=>setQuery(e.target.value)}/></label>}
    <label>Location <span>(optional)</span><input maxLength="48" placeholder="City or Remote" value={city} onChange={e=>setCity(e.target.value)}/></label>
    <button disabled={!match&&!query.trim()} className="primary"><Search size={17}/> Search jobs</button>
  </form>
}

export function UploadForm({initial, onSubmit}) {
  const [file,setFile]=useState(initial), [match,setMatch]=useState(false), [over,setOver]=useState(false)
  const [loading,setLoading]=useState(false), [sampleError,setSampleError]=useState('')
  async function trySample(){
    setLoading(true);setSampleError('')
    try{
      const response=await fetch('/fictional-resume.docx')
      if(!response.ok)throw Error()
      const sample=new File([await response.blob()],'fictional-resume.docx')
      setFile(current=>current||sample)
    }catch{
      setSampleError('Couldn’t load the sample. Try again or choose a file.')
    }finally{setLoading(false)}
  }
  const error=file&&(!/\.(docx|pdf)$/i.test(file.name)?'Choose a PDF or DOCX file.':(!file.size||file.size>5242880)?'Choose a non-empty file up to 5 MB.':'')
  return <form className="fields" onSubmit={e=>{e.preventDefault();if(file&&!error)onSubmit(file,match)}}>
    <p>Use your own résumé or a fictional example. I’ll extract your skills, experience and education.</p>
    <label className={'drop '+(over?'over':'')} onDragOver={e=>{e.preventDefault();setOver(true)}} onDragLeave={()=>setOver(false)}
      onDrop={e=>{e.preventDefault();setOver(false);setFile(e.dataTransfer.files[0])}}>
      {file?<FileText/>:<UploadCloud/>}<strong>{file?file.name:'Choose a file or drop it here'}</strong>
      <span>{file?'Choose another file':'PDF or Word (.docx) up to 5 MB'}</span>
      <input type="file" aria-label="Choose résumé" accept=".pdf,.docx" onChange={e=>setFile(e.target.files[0])}/>
    </label>
    {!file&&<button className="sample-resume" type="button" disabled={loading} onClick={trySample}>
      <FileText size={16}/>{loading?'Loading sample…':'Try a fictional résumé'}
    </button>}
    {(error||(!file&&sampleError))&&<span role="alert">{error||sampleError}</span>}
    <label className="checkbox"><input type="checkbox" checked={match} onChange={e=>setMatch(e.target.checked)}/>Also find matching jobs</label>
    <div className="note"><ShieldCheck size={18}/><div>The app reads your résumé on its own server and discards the file. Only the extracted profile stays in this chat.{match?' Alumnx Jobs will receive that profile for matching.':''}</div></div>
    <button className="primary" disabled={!file||!!error}>{match?'Review and find jobs':'Review résumé'} <ArrowRight size={17}/></button>
  </form>
}

const gatewayReasons={
  rate:'Gemini reached its minute limit.',
  monthly:'The shared Gemini budget is used up until the first of next month.',
  balance:'The remaining Gemini balance may be too low for this request.',
  upstream:'Gemini is temporarily unavailable.',
  auth:'Gemini access needs attention.',
  model:'The selected Gemini model is unavailable.',
  size:'This request was too long for Gemini.'
}

function RefreshBalance({checkedAt,onRefresh,pending}){
  const [busy,setBusy]=useState(false)
  const [failed,setFailed]=useState(false)
  const [cooldown,setCooldown]=useState(false)
  useEffect(()=>{
    const delay=Date.parse(checkedAt)+60000-Date.now()
    if(!(delay>0)){setCooldown(false);return}
    setCooldown(true)
    const timer=setTimeout(()=>setCooldown(false),Math.min(delay,60000))
    return ()=>clearTimeout(timer)
  },[checkedAt])
  async function refresh(){
    setBusy(true);setFailed(false)
    try{await onRefresh()}catch{setFailed(true)}finally{setBusy(false)}
  }
  return <div className="balance-actions">
    <button type="button" onClick={refresh} disabled={pending||busy||cooldown} aria-label="Refresh Gemini balance">
      <RefreshCw size={14} aria-hidden="true"/>{busy?'Refreshing…':'Refresh'}
    </button>
    <span role="status">{failed?'Couldn’t refresh. Try again later.':cooldown?'Refresh once per minute.':''}</span>
  </div>
}

// This is the shared balance reported by Alumnx. Browser and date filters only
// affect estimated costs, so they should never be deducted from this figure.
export function GatewayBalance({gateway,onRefresh,pending}){
  if(!gateway)return null
  const {remainingUsd,limitUsd,checkedAt,blocked,syncError}=gateway
  const timestamp=Date.parse(checkedAt)
  const synced=Number.isFinite(timestamp)
  const known=Number.isFinite(remainingUsd)
  return <section className="balance" aria-label="Shared Gemini budget">
    <div className="balance-info">
      <div className="balance-title"><Coins size={16} aria-hidden="true"/>Shared Gemini budget · USD</div>
      <div className="balance-amount" aria-live="polite">
        <strong>{known?money(remainingUsd)+' left':'Balance unknown'}</strong>
        {Number.isFinite(limitUsd)&&<span>{money(limitUsd)} monthly limit</span>}
      </div>
    </div>
    <div className="balance-sync">
      {synced?<time dateTime={checkedAt}>Last synced {new Date(timestamp).toLocaleString(undefined,
        {month:'short',day:'numeric',hour:'numeric',minute:'2-digit'})}</time>:<span>Awaiting first balance check</span>}
      {syncError&&<span role="status">Alumnx couldn’t confirm the latest balance.</span>}
      {gatewayReasons[blocked]&&<span>{gatewayReasons[blocked]}</span>}
    </div>
    {onRefresh&&<RefreshBalance checkedAt={checkedAt} onRefresh={onRefresh} pending={pending}/>}
  </section>
}

export function Settings({services,onRefresh,pending}) {
  return <div className="fields"><p>Chats are linked to this browser for up to 180 days. Delete a conversation to erase it and any saved replies.</p>
    <h3>Assistant services</h3>
    {[
      ['Alumnx knowledge base',services.knowledge,'Imported','Awaiting import'],
      ['Gemini',services.gemini&&!services.gateway?.blocked,'Configured','Using local analysis'],
      ['Alumnx Jobs',services.jobs,'Configured','Not connected']
    ].map(([name,active,yes,no])=><div className="row service" key={name}>
      {active?<CircleCheck size={18}/>:<CircleDashed size={18}/>} <b>{name}</b><span>{active?yes:no}</span>
    </div>)}
    <GatewayBalance gateway={services.gateway} onRefresh={onRefresh} pending={pending}/>
    <p className="note">{services.gateway
      ?'Talent Hunt organizers log Gemini requests and replies. Keep personal and confidential details out of chat. '
      :services.gemini?'Gemini may process recent messages and source excerpts. ':''}
      The app reads résumés on its own server. It never sends files to Gemini.</p>
    <a className="link" href="https://docs.google.com/document/d/12lz4L7rbOod86ouZ_ir5pd_uwySbnuw6uUKwNaZcd84/edit?usp=sharing" target="_blank" rel="noreferrer">Read the Alumnx knowledge base <ExternalLink size={14}/></a>
  </div>
}

export function money(n){
  return n==null?'Unknown':n>0&&n<.000001?'<$0.000001':'$'+n.toLocaleString('en-US',{minimumFractionDigits:2,maximumFractionDigits:6})
}

export function summarize(replies){
  const calls=replies.flatMap(m=>m.stages||[{}])
  const sum=key=>calls.every(c=>Number.isFinite(c[key]))?calls.reduce((v,c)=>v+c[key],0):null
  const input=sum('input'), output=sum('output')
  return {input,output,cost:sum('cost'),tokens:input==null||output==null?null:input+output}
}

export function Usage({messages, query, analytics, gateway}){
  const replies=messages.filter(m=>m.role==='assistant')
  const current=query?[query]:replies
  const totals=summarize(current)
  return <div className="fields">
    <div className="stats"><span>Input tokens<b>{totals.input??'Unknown'}</b></span>
      <span>Output tokens<b>{totals.output??'Unknown'}</b></span><span>Est. cost<b>{money(totals.cost)}</b></span></div>
    {!current.length&&<p>Usage will appear here after your first question.</p>}
    {[...current].reverse().map((m,i)=><details key={m.id} className="usage" open={i===0}>
      <summary><ChevronDown size={16}/>{messages[messages.indexOf(m)-1]?.text}</summary>
      {m.stages.map((s,j)=><div key={j} className="row stage"><div><b>{s.stage}</b>
        <small>{s.model||'Local'} · {s.input??'?'} in / {s.output??'?'} out</small></div>{money(s.cost)}</div>)}
    </details>)}
    <p>These estimates use token rates in USD. Local analysis uses zero model tokens. Missing usage or prices appear as unknown.</p>
    {!query&&<GatewayBalance gateway={gateway}/>}
    <button className="secondary" onClick={analytics}><BarChart3 size={16}/> View analytics</button>
  </div>
}

function Profile({profile:p}){
  return <div className="profile">
    <b>{p.roles.join(', ')||'Résumé summary'}</b>
    <div className="tags">{p.skills.map(s=><span key={s}>{s}</span>)}</div>
    <div><CalendarDays size={16}/>{p.experienceYears==null?'Experience not identified':Math.round(p.experienceYears*12)+' '+(Math.round(p.experienceYears*12)===1?'month':'months')+' of experience'}</div>
    <div><GraduationCap size={17}/>{p.education.join(', ')||'Education not identified'}</div>
  </div>
}

function Job({job:j}){
  return <section className="job">
    <div className="row"><b>{j.title}</b>{j.fitScore!=null&&<strong className="fit">{j.fitScore}/100 fit</strong>}</div>
    <div className="company">{[j.company,j.location].filter(Boolean).join(' · ')}</div>
    {j.score!=null&&<div className="skill-match"><span>Skill match</span><meter min={0} max={100} value={j.score} aria-label="Listed skills matched"/><b>{j.score}%</b></div>}
    {!!j.matched.length&&<div className="tags">{j.matched.map(s=><span key={s}>{s}</span>)}</div>}
    {!!j.gaps.length&&<p>Skills to verify or learn — {j.gaps.join(', ')}</p>}
    {j.reasons.map((r,i)=><small key={i}>{r}</small>)}
    <a className="link" href={j.url} target="_blank" rel="noreferrer">View opening <ArrowUpRight size={16}/></a>
  </section>
}

function Evidence({sources}){
  return <details className="evidence"><summary><BookOpen size={15}/>{sources.length===1?sources[0].title:sources.length+' sources'}<ChevronDown size={14}/></summary>
    {sources.map((s,i)=><div key={i}>
      {s.url?<a className="link" href={s.url} target="_blank" rel="noreferrer">{s.title} <ExternalLink size={13}/></a>:<b>{s.title}</b>}
      <p>{s.excerpt}</p>
    </div>)}
  </details>
}

export const time=iso=>new Date(iso).toLocaleTimeString([],{hour:'2-digit',minute:'2-digit'})
export function Message({m,last,send,change,showUsage,upload,searchJobs,settings,notice}){
  const [copied,setCopied]=useState(false)
  const [visibleJobs,setVisibleJobs]=useState(8)
  const user=m.role==='user'
  async function copy(){
    try {
      await navigator.clipboard.writeText([m.text,...(m.jobs||[]).map(j=>j.title+' '+j.url)].join('\n'))
      setCopied(true)
      setTimeout(()=>setCopied(false),1600)
    }catch{notice('Select the text to copy it from this browser.')}
  }
  return <article id={'msg-'+m.id} className={user?'message you':'message bot'}>
    <div className="bubble">
      {user&&m.attachment&&<span className="attachment"><FileText size={15}/> Résumé</span>}
      <div className="prose">{m.text}</div>
      {m.profile&&<Profile profile={m.profile}/>}
      {m.jobs?.some(j=>j.fitScore!=null)&&<details className="fit-info">
        <summary>How is fit calculated?</summary>
        Skills carry 60 points, experience 25 and education 15. I only score criteria the listing provides and scale the result to 100. This describes résumé evidence and cannot predict hiring odds.
      </details>}
      {m.jobs?.slice(0,visibleJobs).map(job=><Job key={job.url} job={job}/>)}
      {m.jobs?.length>visibleJobs&&<div className="followups"><button type="button" onClick={()=>setVisibleJobs(n=>n+8)}>Show more jobs ({m.jobs.length-visibleJobs} remaining)</button></div>}
      {m.category==='Programs'&&!!m.sources?.length&&<p><a className="link" href="https://alumnx.com/programs" target="_blank" rel="noreferrer">View official Alumnx programs <ExternalLink size={14}/></a></p>}
      {!!m.sources?.length&&<Evidence sources={m.sources}/>}
      {m.modelUnavailable&&last&&<small>{gatewayReasons[m.gatewayReason]||'Gemini was unavailable.'} I used local analysis.</small>}
      <div className="stamp">
        {!user&&<button onClick={()=>showUsage(m)} title="View usage for this reply"><Layers size={12}/> {summarize([m]).tokens??'Unknown'} tokens</button>}
        <time>{time(m.createdAt)}</time>{user&&<CheckCheck size={15}/>}
      </div>
    </div>
    {!user&&<div className="tools">
      <div role="group" aria-label="Rate this reply">
        {[[Smile,'happy','Happy'],[Meh,'neutral','Neutral'],[Frown,'unhappy','Not happy']].map(([Icon,id,label])=>
          <IconButton key={id} label={label} aria-pressed={m.feedback===id} onClick={()=>change(m,'feedback',m.feedback===id?null:id)}>
            <Icon/>
          </IconButton>)}
      </div>
      <IconButton label={copied?'Copied':'Copy reply'} onClick={copy}>{copied?<Check/>:<Copy/>}</IconButton>
      <IconButton label={m.saved?'Unsave reply':'Save reply'} aria-pressed={m.saved} onClick={()=>change(m,'saved',!m.saved)}>
        <Bookmark fill={m.saved?'currentColor':'none'}/>
      </IconButton>
    </div>}
    {last&&!user&&<div className="followups">
      {m.followups?.map(q=><button key={q} onClick={()=>send(q)}>{q}</button>)}
      {m.needsResume&&<button onClick={upload}><Paperclip size={14}/>Attach résumé</button>}
      {m.jobStatus==='unconfigured'&&<button onClick={settings}>Connection status</button>}
      {m.search&&m.jobStatus!=='unconfigured'&&<button onClick={()=>searchJobs(m.search)}>{m.jobStatus==='error'?'Try again':'Refine search'}</button>}
    </div>}
  </article>
}
