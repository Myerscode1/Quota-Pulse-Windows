// <!-- Lucian UX/UI Prompt #438 · MIT License (c) 2026 Seokwoooo · https://lucianlabs.dev/uxui-prompt/#438 -->
import {useLayoutEffect,useRef} from 'react'
export function Refresh({busy,failed,refresh,en,reduced}){
 const ref=useRef(null),api=useRef(null)
 useLayoutEffect(()=>{
  const root=ref.current
  var b = root.querySelector('.u438-b'), lbl = root.querySelector('.u438-l'), live = root.querySelector('.u438-live');
  var rm = reduced || window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  var T = en ? {busy:'Updating quota',ok:'Quota updated',error:'Quota update failed'} : {busy:'更新额度中',ok:'额度已更新',error:'未获取到实时额度'};
  var full = 0, started=0, t1 = 0, t2 = 0, t3 = 0;
  function measure() {
    if (b.dataset.s !== 'idle') return;
    b.style.setProperty('--w', 'auto');
    var w = lbl.getBoundingClientRect().width / (root.getBoundingClientRect().width / root.offsetWidth || 1);
    if (!w) { full = 0; return; }
    full = Math.ceil(w);
    b.style.setProperty('--w', full + 'px');
  }
  function set(s) {
    b.dataset.s = s;
    if (s === 'busy') { b.setAttribute('aria-busy', 'true'); b.setAttribute('aria-disabled', 'true'); }
    else b.removeAttribute('aria-busy');
    if (s === 'idle') b.removeAttribute('aria-disabled');
  }

  function reset(){
    b.classList.add('is-grow')
    set('idle')
    b.style.setProperty('--w',full+'px')
    t3=setTimeout(()=>b.classList.remove('is-grow'),rm?0:700)
  }
  set('idle')
  measure()
  function begin(){
    if(!full)measure()
    clearTimeout(t1);clearTimeout(t2);clearTimeout(t3)
    b.classList.remove('is-down','is-grow')
    b.removeAttribute('title')
    set('busy')
    b.style.setProperty('--w','48px')
    live.textContent=T.busy
    started=performance.now()
  }
  function finish(error){
    if(b.dataset.s!=='busy')return
    if(error){
      live.textContent=T.error;b.title=T.error;reset();return
    }
    // Wait for the real completion event. The demo duration is only a minimum.
    t1=setTimeout(()=>{
      b.style.setProperty('--w',full+'px')
      set('ok');live.textContent=T.ok
      t2=setTimeout(reset,rm?600:1000)
    },Math.max(0,(rm?400:1350)-(performance.now()-started)))
  }
  api.current={begin,finish}
  return ()=>{clearTimeout(t1);clearTimeout(t2);clearTimeout(t3)}
 },[en,reduced])
 useLayoutEffect(()=>{if(busy)api.current.begin();else api.current.finish(failed)},[busy,en,reduced])
 const up=e=>e.currentTarget.classList.remove('is-down')
 const events={onPointerDown:e=>{if(e.button===0&&e.currentTarget.dataset.s==='idle')e.currentTarget.classList.add('is-down')},
 onPointerUp:up,onPointerCancel:up,onPointerLeave:up,onClick:e=>{if(!busy&&e.currentTarget.dataset.s==='idle')refresh()}}
 return (<div ref={ref} className="ux u438">
  <button {...events} type="button" className="u438-b" data-s="idle"><span className="u438-l">{en?'Refresh quota':'刷新额度'}</span><i className="u438-sp" aria-hidden="true"></i><i className="u438-ring" aria-hidden="true"></i></button>
  <p className="u438-live" role="status"></p>
</div>)
}
