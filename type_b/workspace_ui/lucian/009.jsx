// <!-- Lucian UX/UI Prompt #009 · MIT License (c) 2026 Seokwoooo · https://lucianlabs.dev/uxui-prompt/#009 -->
import {useLayoutEffect,useRef} from 'react'
export function Rolling({label,alternate,on,onChange}){
 const ref=useRef(null)
 useLayoutEffect(()=>{
  const root=ref.current
  Array.prototype.forEach.call(root.querySelectorAll('.u009-face'), function (face) {
    face.replaceChildren(); Array.from(face.dataset.t).forEach(function (ch, i) {
      var s = document.createElement('span');
      s.textContent = ch === ' ' ? ' ' : ch;
      s.dataset.c = ch === ' ' ? ' ' : ch;
      s.style.setProperty('--i', i);
      face.appendChild(s);
    });
  });

 },[label,alternate])
 return (<div ref={ref} className={'ux u009'+(on?' is-on':'')}>
  <button className="u009-btn" type="button" aria-pressed={on} onClick={()=>onChange(!on)}>
    <span className="u009-fill" aria-hidden="true"></span>
    <span className="u009-word" aria-hidden="true">
      <span className="u009-face" data-t={label}></span>
      <span className="u009-face" data-t={alternate}></span>
    </span>
    <span className="u009-sr">{on?alternate:label}</span>
    <span className="u009-orb" aria-hidden="true">
      <svg viewBox="0 0 24 24"><path d="M7 17L17 7M9 7h8v8"/></svg>
      <svg viewBox="0 0 24 24"><path d="M7 17L17 7M9 7h8v8"/></svg>
    </span>
  </button>
</div>)
}
