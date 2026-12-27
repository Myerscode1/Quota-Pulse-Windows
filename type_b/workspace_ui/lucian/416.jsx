// <!-- Lucian UX/UI Prompt #416 · MIT License (c) 2026 Seokwoooo · https://lucianlabs.dev/uxui-prompt/#416 -->
import {useLayoutEffect,useRef} from 'react'
export function Seg({items,value,onChange,label,panel,icon:Icon}){
 const ref=useRef(null)
 const cur=Math.max(0,items.findIndex(x=>x[0]===value))
 const prior=useRef(cur)
 useLayoutEffect(()=>{
  const tl=ref.current,th=tl.querySelector('.u416-th'),tabs=tl.querySelectorAll('.u416-tab')
  function thumb(i, dir) {
    var t = tabs[i], W = tl.clientWidth;
    th.style.setProperty('--tl', dir > 0 ? '.62s' : '.38s');
    th.style.setProperty('--tr', dir > 0 ? '.38s' : '.62s');
    th.style.setProperty('--l', t.offsetLeft + 'px');
    th.style.setProperty('--r', (W - t.offsetLeft - t.offsetWidth) + 'px');
  }

  function reset(){th.style.transition='none';thumb(cur,1);void th.offsetWidth;th.style.transition=''}
  if(cur===prior.current)reset()
  else thumb(cur,cur>prior.current?1:-1)
  prior.current=cur
  let width=tl.clientWidth
  const ro=new ResizeObserver(()=>{if(tl.clientWidth!==width){width=tl.clientWidth;reset()}})
  ro.observe(tl)
  return ()=>ro.disconnect()
 },[cur,items.length])
 function key(e){
  const n=items.length,to=e.key==='ArrowRight'?cur+1:e.key==='ArrowLeft'?cur-1:e.key==='Home'?0:e.key==='End'?n-1:null
  if(to===null)return
  e.preventDefault()
  const target=(to+n)%n
  onChange(items[target][0])
  ref.current.querySelectorAll('.u416-tab')[target].focus({preventScroll:true})
 }
 return <div className="ux u416"><div className="u416-tl" role={panel?'tablist':'radiogroup'} aria-label={label} ref={ref} onKeyDown={key}>
 <span className="u416-th" aria-hidden="true"/>
 {items.map(([id,title,_,symbol],i)=><button className="u416-tab" type="button" key={id}
 role={panel?'tab':'radio'} aria-controls={panel} aria-selected={panel?cur===i:undefined} aria-checked={panel?undefined:cur===i}
 tabIndex={cur===i?0:-1} onClick={()=>onChange(id)}>{symbol&&Icon&&<Icon name={symbol}/>}{title}</button>)}
 </div></div>
}
