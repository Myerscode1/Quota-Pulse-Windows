// <!-- Lucian UX/UI Prompt #433 · MIT License (c) 2026 Seokwoooo · https://lucianlabs.dev/uxui-prompt/#433 -->
import {useLayoutEffect,useRef} from 'react'
export function Switch({label,checked,onChange}){
 const ref=useRef(null)
 useLayoutEffect(()=>{
  const root=ref.current
  const ctl=new AbortController()
  const sw=root.querySelector('.u433-sw-row')
  const listen=(target,type,fn)=>target.addEventListener(type,fn,{signal:ctl.signal})
  listen(sw,'pointerdown',e=>{if(e.button===0)sw.classList.add('is-press')})
  const end=()=>sw.classList.remove('is-press')
  for(const t of ['pointerup','pointerleave','pointercancel'])listen(sw,t,end)
  const input=sw.querySelector('input')
  listen(input,'keydown',e=>{if(e.key===' ')sw.classList.add('is-press')})
  listen(input,'keyup',end)
  listen(input,'blur',end)
  return ()=>ctl.abort()
 },[])
 return <div ref={ref} className="ux u433"><label className="u433-row u433-sw-row">{label}<input className="u433-in" type="checkbox" role="switch" checked={checked} onChange={e=>onChange(e.target.checked)}/><span className="u433-sw" aria-hidden="true"/></label></div>
}
