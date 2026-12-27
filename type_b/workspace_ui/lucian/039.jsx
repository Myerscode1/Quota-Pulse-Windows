// <!-- Lucian UX/UI Prompt #039 · MIT License (c) 2026 Seokwoooo · https://lucianlabs.dev/uxui-prompt/#039 -->
import {Component,useLayoutEffect,useId,useRef} from 'react'
// Capture the previous DOM only during a selection change. The outgoing
// copy cannot receive a click, retain focus or reopen an old task.
export class PanelMotion extends Component{
 getSnapshotBeforeUpdate(prev){
  if(prev.choice===this.props.choice||document.body.dataset.reduced==='true'||
     matchMedia('(prefers-reduced-motion: reduce)').matches)return null
  const old=this.active.cloneNode(true)
  old.inert=true
  old.setAttribute('aria-hidden','true')
  old.removeAttribute('id')
  old.querySelectorAll('[id]').forEach(n=>n.removeAttribute('id'))
  return old
 }
 clear(){
  clearTimeout(this.timer)
  this.old?.remove()
  this.old=null
 }
 componentWillUnmount(){this.clear()}
 componentDidUpdate(prev,state,old){
  if(prev.choice===this.props.choice)return
  this.clear()
  if(!old)return
  const dir=this.props.choice>prev.choice?1:-1,next=this.active
  this.old=old
  old.classList.add('outgoing')
  next.parentNode.appendChild(old)
  if(this.props.chart){
    void old.offsetWidth
    old.style.setProperty('--d',-dir);old.classList.remove('is-on')
    next.style.transition='none';next.classList.remove('is-on');next.style.setProperty('--d',dir)
    void next.offsetWidth;next.style.transition='';next.classList.add('is-on')
  }else{
    const entering=next.querySelectorAll('.u039-row')
    entering.forEach(r=>{r.style.transition='none';r.style.transform='translateX('+(dir*70)+'%)';r.style.opacity='0'})
    void next.offsetWidth
    entering.forEach(r=>{r.style.transition='';r.style.transform='';r.style.opacity=''})
    old.querySelectorAll('.u039-row').forEach(r=>{r.style.transform='translateX('+(-dir*60)+'%)';r.style.opacity='0'})
  }
  this.timer=setTimeout(()=>this.clear(),700)
 }
 render(){
  const {chart,id,children}=this.props
  return <div className={chart?'u416-pv':'u039-panel'}><div id={id} role="tabpanel" tabIndex={chart?0:undefined}
  className={chart?'u416-pn is-on':'u039-list'} ref={el=>this.active=el}>{children}</div></div>
 }
}
export function TaskTabs({items,value,onChange,label,children}){
 const ref=useRef(null),panel=useId(),cur=items.findIndex(x=>x[0]===value)
 const prior=useRef(cur)
 useLayoutEffect(()=>{
  const root=ref.current
  const tabs=root.querySelectorAll('.u039-tab'),pill=root.querySelector('.u039-pill')
  function movePill(animate) {
    var t = tabs[cur];
    if (!animate) pill.style.transition = 'none';
    pill.style.setProperty('--x', t.offsetLeft + 'px');
    pill.style.setProperty('--w', t.offsetWidth + 'px');
    if (!animate) { void pill.offsetWidth; pill.style.transition = ''; }
  }

  movePill(prior.current!==cur)
  prior.current=cur
  let width=root.offsetWidth
  const ro=new ResizeObserver(()=>{if(root.offsetWidth!==width){width=root.offsetWidth;movePill(false)}})
  ro.observe(root)
  return ()=>ro.disconnect()
 },[cur])
 return <div className="ux u039">
 <div ref={ref} className="u039-tabs" role="tablist" aria-label={label}>
 <span className="u039-pill" aria-hidden="true"/>
 {items.map(([key,name,count],i)=><button key={key} className="u039-tab" type="button" role="tab"
 aria-selected={i===cur} tabIndex={i===cur?0:-1} aria-controls={panel}
 onClick={()=>onChange(key)} onKeyDown={e=>{
   const d=e.key==='ArrowRight'?1:e.key==='ArrowLeft'?-1:0
   if(d){e.preventDefault();const to=(i+d+items.length)%items.length;onChange(items[to][0]);ref.current.querySelectorAll('.u039-tab')[to].focus()}
 }}>{name} <span>{count}</span></button>)}
 </div>
 <PanelMotion id={panel} choice={cur}>{children}</PanelMotion></div>
}
