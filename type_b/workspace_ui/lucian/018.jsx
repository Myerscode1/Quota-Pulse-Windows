// <!-- Lucian UX/UI Prompt #018 · MIT License (c) 2026 Seokwoooo · https://lucianlabs.dev/uxui-prompt/#018 -->
import {useRef,useLayoutEffect} from 'react'

export function Minutes({value,onChange,en,disabled}){
 const step=useRef(null),q=useRef(value)
 useLayoutEffect(()=>{q.current=value},[value])
 function adjust(delta){
  const next=q.current+delta
  if(disabled)return
  if(next<1||next>120){
   const node=step.current
   node.classList.remove('is-shake')
   void node.offsetWidth
   node.classList.add('is-shake')
   return
  }
  q.current=next
  onChange(next)
 }
 const button=delta=><button className={'u018-b '+(delta>0?'pl':'mi')} type="button" disabled={disabled}
   aria-disabled={disabled||(delta>0?value>=120:value<=1)} aria-label={delta>0?(en?'Add one minute':'增加一分钟'):(en?'Remove one minute':'减少一分钟')}
   onClick={()=>adjust(delta)}><svg viewBox="0 0 20 20"><path d={delta>0?'M10 5v10M5 10h10':'M5 10h10'}/></svg></button>
 return <div className="ux u018"><div className="u018-step" ref={step} role="group" aria-label={en?'Sleep after (minutes)':'入睡等待（分钟）'}
  onKeyDown={e=>{if(['ArrowUp','ArrowDown'].includes(e.key)){e.preventDefault();adjust(e.key==='ArrowUp'?1:-1)}}}>
  {button(-1)}
  <span className="u018-num" aria-live="polite" aria-atomic="true"><span className="u018-sr">{value}</span>
   {[100,10,1].map(n=><span className={'u018-col'+(n>value?' is-hide':'')} key={n} aria-hidden="true"
     style={{width:14,transform:'translateY('+(-34*(Math.floor(value/n)%10))+'px)'}}>
     {Array.from({length:10},(_,d)=><span key={d}>{d}</span>)}
   </span>)}
  </span>{button(1)}
 </div></div>
}
