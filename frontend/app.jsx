import React, {useState, useEffect, useRef} from 'react'
import {createRoot} from 'react-dom/client'
import {ArrowDown, ArrowLeft, BadgeCheck, Bookmark, ChartNoAxesCombined, ChevronDown, ChevronRight,
  ChevronUp, CircleAlert, Clock3, EllipsisVertical, FileText, GraduationCap, Menu, MessageCircle,
  Paperclip, PanelLeftClose, PanelLeftOpen, Plus, Search, SendHorizontal, Settings2,
  ShieldCheck, Smile, SquarePen, Trash2, UserRound, X, BriefcaseBusiness, Layers, Sparkles, LibraryBig} from 'lucide-react'
import Analytics from './Analytics'
import {IconButton, Modal, Message, JobsForm, UploadForm, Usage, Settings, Welcome, time} from './components'
import './style.css'
import './panels.css'

async function api(path, method='GET', body) {
  const file=body instanceof File
  const headers={'X-Alumnx':'chat'}
  if (body) headers['Content-Type']=file?'application/octet-stream':'application/json'
  const r = await fetch('/api/'+path,{method,headers,body:file?body:JSON.stringify(body)})
  if(r.status===204) return
  const data=await r.json().catch(()=>null)
  if (!r.ok || !data) throw Error(typeof data?.detail==='string'?data.detail:'Couldn’t complete that request. Refresh the page and try again.')
  return data
}

const dateLabel=iso=>{
  const date=new Date(iso)
  const today=new Date()
  if(date.toDateString()===today.toDateString())return 'Today'
  today.setDate(today.getDate()-1)
  return date.toDateString()===today.toDateString()?'Yesterday':date.toLocaleDateString(undefined,{day:'numeric',month:'short',year:'numeric'})
}
const nameOf=m=>m.category==='Résumé'?FileText:m.category==='Job search'?BriefcaseBusiness:
  ['Programs','Cohorts'].includes(m.category)?GraduationCap:MessageCircle
const shortcuts=[['What programs does Alumnx offer?',GraduationCap],['When is the next cohort?',Clock3],['Who founded Alumnx?',Sparkles]]

function Sidebar({threads,active,open,collapse,modal,analytics,close}){
  const [term,setTerm]=useState('')
  const list=threads.filter(t=>t.messages.some(m=>m.text.toLowerCase().includes(term.trim().toLowerCase())))
  const create=()=>{setTerm('');open(null)}
  return <aside className="side">
    <div className="brand row"><div><img className="alumnx-logo" src="/logo.svg" alt=""/> Alumnx <span>AI</span></div>
      <IconButton className="wide" label="Collapse sidebar" onClick={collapse}><PanelLeftClose/></IconButton>
      <IconButton className="narrow" label="Close sidebar" onClick={close}><X/></IconButton>
    </div>
    <div className="side-in">
      <button className="primary start" onClick={create}><Plus size={19}/>New chat<kbd>Ctrl K</kbd></button>
      <div className="search-box"><Search size={17}/><input value={term} onChange={e=>setTerm(e.target.value)}
        placeholder="Search chats" aria-label="Search chats"/>{term&&<IconButton label="Clear search" onClick={()=>setTerm('')}><X/></IconButton>}</div>
      <div className="recent">
        <h3>{term?'Search results':'Recent chats'}</h3>
        {!active&&!term&&<button className="thread current" onClick={create}><MessageCircle/><span>New conversation</span></button>}
        {list.map(t=>{
          const Icon=nameOf(t.messages[1])
          return <button className={'thread '+(active===t.id?'current':'')} key={t.id} title={t.title} onClick={()=>open(t.id)}>
            <Icon/><span>{t.title}</span>
          </button>
        })}
        {term&&!list.length&&<p className="hint">No chats match your search.</p>}
        {!threads.length&&!term&&<div className="starter-list">
          <h3>Get started</h3>
          {shortcuts.map(([q,Icon])=><button className="thread prompt" key={q} onClick={()=>open(null,null,q)}>
            <Icon/><span>{q}</span></button>)}
        </div>}
      </div>
      <div className="side-end">
        <button className="thread" onClick={()=>modal('saved')}><Bookmark/><span>Saved replies</span>
          {!!threads.some(t=>t.messages.some(m=>m.saved))&&<b>{threads.flatMap(t=>t.messages).filter(m=>m.saved).length}</b>}
        </button>
        <button className="thread" onClick={analytics}><ChartNoAxesCombined/><span>Analytics</span></button>
      </div>
    </div>
    <button className="account" onClick={()=>modal('settings')}>
      <i><UserRound size={19}/></i><span><b>Personal workspace</b><small>This browser</small></span><Settings2 size={18}/>
    </button>
  </aside>
}

function ConversationSearch({messages, onClose, jump}){
  const [text,setText]=useState(''), [spot,setSpot]=useState(0)
  const find=messages.filter(m=>text.trim()&&m.text.toLowerCase().includes(text.trim().toLowerCase()))
  function move(n){if(find.length) setSpot((spot+n+find.length)%find.length)}
  useEffect(()=>{if(find[spot])jump(find[spot].id)},[text,spot])
  return <div className="finder">
    <Search size={17}/><input autoFocus placeholder="Find in this chat" aria-label="Find in this chat" value={text}
      onChange={e=>{setText(e.target.value);setSpot(0)}} onKeyDown={e=>{if(e.key==='Enter')move(1);if(e.key==='Escape')onClose()}}/>
    <span>{text&&(find.length?(spot+1)+' / '+find.length:'No matches')}</span>
    <IconButton label="Previous match" disabled={!find.length} onClick={()=>move(-1)}><ChevronUp/></IconButton>
    <IconButton label="Next match" disabled={!find.length} onClick={()=>move(1)}><ChevronDown/></IconButton>
    <IconButton label="Close search" onClick={onClose}><X/></IconButton>
  </div>
}

const titles={jobs:'Find jobs',upload:'Review your résumé',settings:'Workspace settings',saved:'Saved replies',
  usage:'Conversation usage',reply:'Reply usage',remove:'Delete this chat?'}
const emojis=['👋','🙂','👍','🎓','💼','✨','🙏','✅','🙌','🤔','💡','❤️']
function App(){
  const [threads,setThreads]=useState([]), [services,setServices]=useState({})
  const [active,setActive]=useState(null), [view,setView]=useState('chat')
  const [collapsed,setCollapsed]=useState(false), [drawer,setDrawer]=useState(false)
  const [popup,setPopup]=useState(''), [dialog,setDialog]=useState(null)
  const [text,setText]=useState(''), [pending,setPending]=useState(null)
  const [error,setError]=useState(''), [ready,setReady]=useState(false)
  const [toast,setToast]=useState(''), [below,setBelow]=useState(false)
  const target=useRef(null)
  const feed=useRef(),input=useRef(),timer=useRef(),busy=useRef(false)
  const thread=threads.find(t=>t.id===active), messages=thread?.messages||[]
  const profile=messages.findLast(m=>m.profile)?.profile
  const saved=threads.flatMap(t=>t.messages.filter(m=>m.saved).map(m=>({...m,tid:t.id,title:t.title})))
  function notice(msg){setToast(msg);clearTimeout(timer.current);timer.current=setTimeout(()=>setToast(''),2800)}
  function modal(kind,value){setDrawer(false);setPopup('');setDialog(kind?{kind,value}:null)}
  const close=()=>setDialog(null)
  const analytics=()=>{close();setDrawer(false);setPopup('');setView('analytics')}
  function jump(id){
    const el=document.getElementById('msg-'+id)
    if(el){el.scrollIntoView({block:'center'});el.animate([{opacity:.45},{opacity:1}],{duration:600})}
  }
  function open(id,mid=null,question=null){
    if (busy.current){notice('Please wait for the current response.');return}
    setActive(id);setPopup('');setDrawer(false);close();setView('chat');setText('');setError('')
    target.current=mid
    if(mid&&id===active&&view==='chat'){jump(mid);target.current=null}
    if(question) send(question,{},null)
    else if(!id) requestAnimationFrame(()=>input.current?.focus())
  }
  const upload=()=>modal('upload')
  const searchJobs=options=>modal('jobs',options)
  async function load(){
    try{
      const data=await api('state')
      setThreads(data.threads);setServices(data.services)
      const id=localStorage.getItem('alumnx.chat')
      setActive(data.threads.some(t=>t.id===id)?id:null);setReady(true);setError('')
    }catch{setError('Couldn’t load your conversations. Check the connection and retry.')}
  }
  async function refreshGateway(){
    const gateway=await api('gateway/refresh','POST',{})
    setServices(prev=>({...prev,gateway}))
  }
  useEffect(()=>{load()},[])
  useEffect(()=>{
    if(ready) localStorage.setItem('alumnx.chat',active||'')
  },[active,ready])
  useEffect(()=>{
    function key(e){
      if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&!dialog){
        e.preventDefault();open(null)
      }
      if(e.key==='Escape'){setPopup('');setDrawer(false)}
    }
    window.addEventListener('keydown',key)
    return ()=>window.removeEventListener('keydown',key)
  },[dialog])
  useEffect(()=>{
    if (!feed.current) return
    if(target.current){jump(target.current);target.current=null}
    else {
      const pane=feed.current
      const last=!pending&&pane.querySelector('.messages > .bot:last-child')
      // Keep the first job or the start of a long answer in view.
      if(last&&last.offsetHeight>pane.clientHeight-32){
        pane.scrollTop+=last.getBoundingClientRect().top-pane.getBoundingClientRect().top-18
      }else pane.scrollTop=pane.scrollHeight
      setBelow(pane.scrollHeight-pane.scrollTop-pane.clientHeight>200)
    }
  },[active,messages.length,view,pending])
  useEffect(()=>{
    const el=input.current
    if(el){el.style.height='auto';el.style.height=Math.min(130,el.scrollHeight)+'px'}
  },[text,view])
  async function send(raw,options={},tid=active){
    const value=raw.trim()
    if(!ready||!value||busy.current)return
    setPopup('');setError('');close();setText('')
    busy.current=true;setPending(value)
    try{
      let result
      if(options.file){
        const params=new URLSearchParams({extension:options.file.name.split('.').pop().toLowerCase(),match:String(options.match)})
        if(tid) params.set('thread_id',tid)
        result=await api('resume?'+params,'POST',options.file)
      }else result=await api('chat','POST',{text:value,threadId:tid,...options})
      const {services:latestServices,...updated}=result
      if(latestServices)setServices(latestServices)
      setThreads(prev=>[updated,...prev.filter(t=>t.id!==updated.id)])
      setActive(updated.id)
    }catch(e){
      setError(e.message||'Couldn’t send your request.')
      if(!options.file)setText(value)
    }finally{
      busy.current=false;setPending(null)
      if(window.innerWidth>760)requestAnimationFrame(()=>input.current?.focus())
    }
  }
  async function change(m,field,value){
    const tid=m.tid||active
    try{
      await api('threads/'+tid+'/messages/'+m.id+'/'+field,'PUT',{[field]:value})
      setThreads(all=>all.map(t=>t.id===tid?{...t,messages:t.messages.map(v=>v.id===m.id?{...v,[field]:value}:v)}:t))
      notice(field==='feedback'?(value?'Thanks for your feedback':'Rating removed'):(value?'Reply saved':'Reply removed from saved'))
    }catch(e){notice(e.message)}
  }
  async function remove(){
    try{
      await api('threads/'+active,'DELETE')
      setThreads(ts=>ts.filter(t=>t.id!==active));open(null)
    }catch(e){close();setError(e.message)}
  }
  const menu=what=>setPopup(p=>p===what?'':what)
  const showSide=(drawer?' drawer':'')+(collapsed?' collapsed':'')
  const controls={send,change,upload,searchJobs,notice,showUsage:m=>modal('reply',m),settings:()=>modal('settings')}
  return <div className={'workspace'+showSide} onClick={e=>{if(!e.target.closest('.hasMenu,.finder'))setPopup('')}} >
    {view==='analytics'?<Analytics threads={threads} gateway={services.gateway} onBack={()=>setView('chat')} onOpen={open}/>:<>
      {drawer&&<button className="scrim" aria-label="Dismiss sidebar" onClick={()=>setDrawer(false)}/>}
      <Sidebar threads={threads} active={active} open={open} collapse={()=>setCollapsed(true)} modal={modal} analytics={analytics} close={()=>setDrawer(false)}/>
      <main className="chat">
        <header className="chat-top">
          <IconButton className="narrow" label="Menu" onClick={()=>setDrawer(true)}><Menu/></IconButton>
          {collapsed&&<IconButton label="Show sidebar" className="wide" onClick={()=>setCollapsed(false)}><PanelLeftOpen/></IconButton>}
          <div className="avatar"><img src="/assistant.svg" alt=""/></div>
          <div className="identity">
            <b>Alumnx Assistant <BadgeCheck size={17} fill="#069b76" color="white" strokeWidth={2}/></b>
            <small><i/>{pending?'Thinking…':ready?'Online':'Connecting…'}</small>
          </div>
          <button className="usage-btn" onClick={()=>modal('usage')} aria-label="Conversation usage" title="Conversation usage"><Layers size={16}/> Usage</button>
          {active&&<IconButton className="hasMenu" label="Find in chat" onClick={()=>menu('find')}><Search/></IconButton>}
          <div className="hasMenu">
            <IconButton label="Chat options" onClick={()=>menu('options')}><EllipsisVertical/></IconButton>
            {popup==='options'&&<div className="menu">
              <button onClick={()=>open(null)}><SquarePen/>New chat</button>
              <button onClick={()=>modal('saved')}><Bookmark/>Saved replies</button>
              <button onClick={analytics}><ChartNoAxesCombined/>Analytics</button>
              <button onClick={()=>modal('settings')}><Settings2/>Workspace settings</button>
              {active&&<button className="danger" disabled={!!pending} onClick={()=>modal('remove')}><Trash2/>Delete chat</button>}
            </div>}
          </div>
        </header>
        {popup==='find'&&<ConversationSearch messages={messages} onClose={()=>setPopup('')} jump={jump}/>}
        <div className="canvas" onDragOver={e=>e.preventDefault()} onDrop={e=>{e.preventDefault();if(!pending&&e.dataTransfer.files[0])modal('upload',e.dataTransfer.files[0])}}>
          <div ref={feed} className="feed" onScroll={e=>{const f=e.currentTarget;setBelow(f.scrollHeight-f.scrollTop-f.clientHeight>200)}}>
            {!ready?<div className="waiting">{error?<button className="primary" onClick={load}>Retry connection</button>:'Opening chats…'}</div>:
              !messages.length&&!pending?<Welcome send={send} upload={upload} searchJobs={()=>searchJobs()}/>:
              <div className="messages" role="log" aria-label="Chat messages">
                {messages.map((m,i)=><React.Fragment key={m.id}>
                  {(!i||dateLabel(messages[i-1].createdAt)!==dateLabel(m.createdAt))&&<div className="date">{dateLabel(m.createdAt)}</div>}
                  <Message m={m} last={i===messages.length-1&&!pending} {...controls}/>
                </React.Fragment>)}
                {pending&&<><article className="message you"><div className="bubble prose">{pending}</div></article>
                  <div className="thinking" aria-label="Waiting for assistant"><i/><i/><i/></div></>}
              </div>}
          </div>
          <footer className="bottom">
            {below&&<IconButton className="jump" label="Newest message" onClick={()=>{feed.current.scrollTop=feed.current.scrollHeight}}><ArrowDown/></IconButton>}
            {error&&<div className="error" role="alert"><CircleAlert size={17}/>{error}{ready&&<IconButton label="Dismiss" onClick={()=>setError('')}><X/></IconButton>}</div>}
            <form className="composer" onSubmit={e=>{e.preventDefault();send(text)}}>
              <IconButton className="paper" label="Attach résumé" disabled={!ready||!!pending} onClick={upload}><Paperclip/></IconButton>
              <textarea ref={input} rows={1} aria-label="Message Alumnx Assistant" maxLength={3000} value={text} disabled={!ready}
                placeholder={pending?'Write your next message…':'Type a message…'} onChange={e=>setText(e.target.value)}
                onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();send(text)}}}/>
              <div className="hasMenu">
                <IconButton label="Add emoji" onClick={()=>menu('emoji')}><Smile/></IconButton>
                {popup==='emoji'&&<div className="emoji-menu">{emojis.map(icon=><button type="button" key={icon} onClick={()=>{
                  setText(s=>(s+icon).slice(0,3000));setPopup('');input.current.focus()
                }}>{icon}</button>)}</div>}
              </div>
              <button className="send" aria-label="Send message" disabled={!text.trim()||!!pending}><SendHorizontal size={21}/></button>
            </form>
            <div className="privacy"><ShieldCheck size={14}/><span>{services.gateway
              ?'Organizers log Gemini requests and replies. Keep private details out of chat.'
              :services.gemini?'Gemini may process recent messages. Keep private details out of chat.'
              :'Chat history is linked to this browser.'}</span></div>
          </footer>
        </div>
      </main>
    </>}
    {dialog&&<Modal title={titles[dialog.kind]} onClose={close} key={dialog.kind}>
      {dialog.kind==='jobs'&&<JobsForm profile={profile} onSubmit={send} initial={dialog.value}/>}
      {dialog.kind==='upload'&&<UploadForm initial={dialog.value} onSubmit={(file,match)=>send(match?'Review my résumé and find matching jobs.':'Review my résumé.',{file,match})}/>}
      {dialog.kind==='settings'&&<Settings services={services} onRefresh={refreshGateway} pending={!!pending}/>}
      {['usage','reply'].includes(dialog.kind)&&<Usage messages={messages} query={dialog.value} analytics={analytics}
        gateway={services.gateway}/>}
      {dialog.kind==='saved'&&<div className="fields">{saved.length?saved.map(m=><div className="saved" key={m.id}>
        <button onClick={()=>open(m.tid,m.id)}><b>{m.title}</b><span>{m.text}</span></button>
        <IconButton label="Unsave reply" onClick={()=>change(m,'saved',false)}><Bookmark fill="currentColor"/></IconButton>
      </div>):<p>Tap the bookmark under a reply to keep it here.</p>}</div>}
      {dialog.kind==='remove'&&<div className="fields"><p>This permanently deletes the messages, extracted profile, ratings and saved replies in this chat.</p>
        <div className="row"><button className="secondary" onClick={close}>Cancel</button><button className="primary red" onClick={remove}>Delete chat</button></div></div>}
    </Modal>}
    {toast&&<div className="toast" role="status">{toast}</div>}
  </div>
}
createRoot(document.getElementById('root')).render(<App/>)
