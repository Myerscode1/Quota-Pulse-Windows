// <!-- Lucian UX/UI Prompt #288 · MIT License (c) 2026 Seokwoooo · https://lucianlabs.dev/uxui-prompt/#288 -->
import {useLayoutEffect,useRef,useId} from 'react'
export function Disclosure({children,open,onChange,label,alternate}){
 const ref=useRef(null),uid=useId()
 useLayoutEffect(()=>{
  const root=ref.current,dt=root.querySelector('.u288-dt'),inn=root.querySelector('.u288-in')
  const measure=()=>{
    const last=inn.querySelectorAll('.task:not(.head)')[3]
    const shut=last?last.getBoundingClientRect().bottom-inn.getBoundingClientRect().top:inn.offsetHeight
    dt.style.height=(open?inn.offsetHeight:Math.ceil(shut))+'px'
  }
  measure()
  const ro=new ResizeObserver(measure)
  ro.observe(inn)
  const last=inn.querySelectorAll('.task:not(.head)')[3]
  if(last)ro.observe(last)
  return ()=>ro.disconnect()
 },[open,children])
 const frame=useRef()
 useLayoutEffect(()=>()=>cancelAnimationFrame(frame.current),[])
 function toggle(){
   const root=ref.current,sc=root.closest('.workbody'),st=root.closest('.tasks')
   const rm=matchMedia('(prefers-reduced-motion: reduce)').matches||document.body.dataset.reduced==='true'
   cancelAnimationFrame(frame.current)
   onChange(!open)
   if(!sc||!st)return
   const y=Math.max(0,sc.scrollTop+st.getBoundingClientRect().top-sc.getBoundingClientRect().top-12)
   if(!open&&sc.scrollTop>=y)return
   if(rm){sc.scrollTop=y;return}
   const y0=sc.scrollTop,t0=performance.now(),ms=650
   function scrollTo(now){
     const k=Math.min(1,(now-t0)/ms),e=k<.5?2*k*k:1-Math.pow(-2*k+2,2)/2
     sc.scrollTop=y0+(y-y0)*e
     if(k<1)frame.current=requestAnimationFrame(scrollTo)
   }
   frame.current=requestAnimationFrame(scrollTo)
 }
 return <div className={'ux u288'+(open?' is-open':'')} ref={ref}>
 <div id={uid} className="u288-dt"><div className="u288-in">{children}</div></div>
 <button type="button" className="u288-mr" aria-expanded={open} aria-controls={uid} onClick={toggle}>
 <span>{open?alternate:label}</span><svg viewBox="0 0 12 12" aria-hidden="true"><path d="M2.5 4.5L6 8l3.5-3.5" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"/></svg></button>
 </div>
}
