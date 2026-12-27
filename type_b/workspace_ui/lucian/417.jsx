// <!-- Lucian UX/UI Prompt #417 · MIT License (c) 2026 Seokwoooo · https://lucianlabs.dev/uxui-prompt/#417 -->
import {useLayoutEffect,useRef,useId,useState} from 'react'
import orbit from '../../quota-pulse.svg'

export function Logo({state='normal'}){
 return <span className="pulseLogo" aria-hidden="true" data-logo={state} dangerouslySetInnerHTML={{__html:orbit}}/>
}
const icons={overview:<svg viewBox="0 0 18 18" aria-hidden="true"><path d="M3 8.2 9 3.2l6 5V15h-3.8v-3.8H6.8V15H3z"/></svg>,tasks:<svg viewBox="0 0 18 18" aria-hidden="true"><path d="M2.6 10.4 4.7 4h8.6l2.1 6.4V14a1 1 0 0 1-1 1H3.6a1 1 0 0 1-1-1z"/><path d="M2.6 10.4h3.7l.9 1.8h3.6l.9-1.8h3.7"/></svg>,analytics:<svg viewBox="0 0 18 18" aria-hidden="true"><rect x="2.8" y="3.3" width="12.4" height="11.4" rx="2.2"/><path d="M7 3.3v11.4M11 3.3v7"/></svg>,history:<svg viewBox="0 0 18 18" aria-hidden="true"><rect x="2.8" y="3.8" width="12.4" height="11.4" rx="2"/><path d="M2.8 7.5h12.4M6.2 2.5v2.6M11.8 2.5v2.6"/></svg>,settings:<svg viewBox="0 0 18 18" aria-hidden="true"><circle cx="9" cy="9" r="2.3"/><path d="M9 2.6v1.8M9 13.6v1.8M2.6 9h1.8M13.6 9h1.8M4.5 4.5l1.3 1.3M12.2 12.2l1.3 1.3M4.5 13.5l1.3-1.3M12.2 5.8l1.3-1.3"/></svg>,
 companion:<svg viewBox="0 0 18 18" aria-hidden="true"><path d="M9 15C-6 4 6 0 9 6c3-6 15-2 0 9Z"/></svg>,
 quick:<svg viewBox="0 0 18 18" aria-hidden="true"><rect x="2" y="3" width="14" height="12" rx="3"/><path d="M8 3v12M8 9h8"/></svg>}
export function Sidebar({logo,pages,page,navigate,en,count,compact}){
 const uid=useId(),root=useRef(null)
 const [rail,toggle]=useState(compact)
 const first=useRef(true)
 useLayoutEffect(()=>{
  const act=root.current.querySelector('[aria-current="page"]')
  const pl=root.current.querySelector('.u417-pl')
  function slide() { pl.style.setProperty('--py', act.parentNode.offsetTop + 'px'); }
  if(first.current)pl.style.transition='none'
  slide()
  if(first.current){void pl.offsetWidth;pl.style.transition='';first.current=false}
 },[page])
 function keys(e,i){
   const its=root.current.querySelectorAll('.u417-it')
   const to=e.key==='ArrowDown'?i+1:e.key==='ArrowUp'?i-1:null
   if(to===null||!its[to])return
   e.preventDefault();its[to].focus()
 }
 return <div ref={root} className={'ux u417'+(rail?' is-rail':'')}>
 <aside className="u417-sb" id={uid} aria-label={en?'Workspace':'工作区'}>
     <div className="u417-hd"><span className="u417-mk" aria-hidden="true"><Logo state={logo}/></span><b className="u417-lb">Quota Pulse</b></div>
 <ul className="u417-nav"><li className="u417-pl" aria-hidden="true"/>
 {Object.entries(pages).map(([id,name],i)=><li key={id}>
 <a className="u417-it" href="#" title={name} aria-current={page===id?'page':undefined} onKeyDown={e=>keys(e,i)}
 onClick={e=>{e.preventDefault();if(id!==page)navigate(id)}}>
 {icons[id]}<span className="u417-lb">{name}</span>
 {id==='tasks'&&count>0&&<span className="u417-bd" aria-hidden="true">{count}</span>}</a></li>)}</ul>
 <button className="u417-tg" type="button" aria-controls={uid} aria-expanded={!rail}
 aria-label={en?(rail?'Expand sidebar':'Collapse sidebar'):(rail?'展开侧栏':'收起侧栏')}
 onClick={()=>toggle(!rail)}><svg viewBox="0 0 12 12" aria-hidden="true"><path d="M7.5 2.5 4 6l3.5 3.5"/></svg></button>
 </aside></div>
}
