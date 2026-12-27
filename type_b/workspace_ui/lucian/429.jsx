// <!-- Lucian UX/UI Prompt #429 · MIT License (c) 2026 Seokwoooo · https://lucianlabs.dev/uxui-prompt/#429 -->
import {useLayoutEffect,useRef} from 'react'
// Only the static Lucian template goes through innerHTML. Task values pass through esc().
const template=`<div class="ux u429">
  <div class="u429-w">
    <label class="u429-f"><svg viewBox="0 0 24 24" aria-hidden="true"><circle cx="11" cy="11" r="6.5"/><path d="m20 20-4.2-4.2"/></svg><input class="u429-in" type="text" role="combobox" aria-expanded="false" aria-autocomplete="list" aria-label="Search" placeholder="Search docs, people, projects" value="" autocomplete="off" spellcheck="false"><kbd class="u429-kb" aria-hidden="true"></kbd></label>
    <div class="u429-dd"><i class="u429-pill" aria-hidden="true"></i><div class="u429-lb" role="listbox"></div></div>
  </div>
  <p class="u429-live" role="status"></p>
</div>`
export function Search({items,query,onChange,en}){
 const container=useRef(null),latest=useRef(),sync=useRef()
 latest.current={items,onChange,query}
 useLayoutEffect(()=>{
  const box=container.current
  box.innerHTML=template
  const root=box.firstElementChild
  var q = function (s) { return root.querySelector(s); };
  var input = q('.u429-in'), kbd = q('.u429-kb'), pill = q('.u429-pill'), lb = q('.u429-lb'), live = q('.u429-live');
  input.value=latest.current.query;
  input.placeholder=en?'Task, project or model':'搜索任务、项目或模型';
  input.setAttribute('aria-label',input.placeholder);
  var mac = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent || '');
  var uid = 'u429' + Math.random().toString(36).slice(2, 7);
  lb.id = uid + 'lb'; input.setAttribute('aria-controls', lb.id);
  kbd.textContent = mac ? '⌘K' : 'Ctrl K';
  var T = en ? { none: 'No results', count: '{n} results' } : {none:'未找到匹配任务',count:'{n} 条建议'};
  var P = { doc: '<path d="M14 3H7.5A2.5 2.5 0 0 0 5 5.5v13A2.5 2.5 0 0 0 7.5 21h9a2.5 2.5 0 0 0 2.5-2.5V8z"/><path d="M14 3v5h5M9 13h6M9 17h4"/>', project: '<rect x="3.5" y="3.5" width="17" height="17" rx="4"/><path d="M8.5 8v8M12 8v5M15.5 8v3"/>', job: '<rect x="3.5" y="7" width="17" height="12.5" rx="2.5"/><path d="M9 7V5.5A1.5 1.5 0 0 1 10.5 4h3A1.5 1.5 0 0 1 15 5.5V7"/>' };

  var list = [], act = -1;
  function esc(s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function hl(s, t) { var i = s.toLowerCase().indexOf(t); return i < 0 ? esc(s) : esc(s.slice(0, i)) + '<mark>' + esc(s.slice(i, i + t.length)) + '</mark>' + esc(s.slice(i + t.length)); }
  function setOpen(v) { root.classList.toggle('is-open', v); input.setAttribute('aria-expanded', v ? 'true' : 'false'); if (!v) input.removeAttribute('aria-activedescendant'); }
  function render() {
    var t = input.value.trim().toLowerCase();
    if (!t) { list = []; setOpen(false); return; }
    list = latest.current.items.filter(function (d) { return d[1].toLowerCase().indexOf(t) >= 0 || d[2].toLowerCase().indexOf(t) >= 0; })
      .sort(function (a, b) { return (a[1].toLowerCase().indexOf(t) === 0 ? 0 : 1) - (b[1].toLowerCase().indexOf(t) === 0 ? 0 : 1); }).slice(0, 4);
    lb.innerHTML = list.length ? list.map(function (d, i) {
      var ic = d[0] === 'person' ? '<span class="u429-ic is-av" aria-hidden="true">' + esc(d[1].charAt(0)) + '</span>' : '<span class="u429-ic" aria-hidden="true"><svg viewBox="0 0 24 24">' + P[d[0]] + '</svg></span>';
      return '<div class="u429-o" role="option" id="' + uid + i + '" aria-selected="false" style="--i:' + i + '">' + ic + '<span class="u429-t">' + hl(d[1], t) + '</span><span class="u429-m">' + esc(d[2]) + '</span><span class="u429-en" aria-hidden="true">↵</span></div>';
    }).join('') : '<div class="u429-no">' + T.none + '</div>';
    var was = root.classList.contains('is-open');
    setOpen(true);
    if (!was) Array.prototype.forEach.call(lb.children, function (o) { o.style.animation = 'none'; void o.offsetWidth; o.style.animation = ''; });
    act = list.length ? 0 : -1;
    paint(true);
    live.textContent = list.length ? T.count.replace('{n}', list.length) : T.none;
  }
  function paint(jump) {
    Array.prototype.forEach.call(lb.querySelectorAll('.u429-o'), function (o, i) { o.setAttribute('aria-selected', i === act ? 'true' : 'false'); });
    if (jump) { pill.style.transition = 'none'; void pill.offsetWidth; }
    pill.style.setProperty('--py', (Math.max(0, act) * 40) + 'px');
    pill.style.setProperty('--po', act >= 0 ? 1 : 0);
    if (jump) { void pill.offsetWidth; pill.style.transition = ''; }
    if (act >= 0) input.setAttribute('aria-activedescendant', uid + act); else input.removeAttribute('aria-activedescendant');
  }
  function choose(i) {
    var d = list[i];
    if (!d) return;
    input.value = d[1]; latest.current.onChange(d[1]);
    setOpen(false);
    live.textContent = d[1];
  }
  input.addEventListener('input', () => { latest.current.onChange(input.value); render(); });
  input.addEventListener('click', function () { if (!root.classList.contains('is-open') && input.value.trim()) render(); });
  input.addEventListener('keydown', function (e) {
    var open = root.classList.contains('is-open');
    if (e.key==='Escape') {
      e.stopPropagation();
      if (e.isComposing || e.repeat) return;
      e.preventDefault();
      if (open) setOpen(false);
      else if (input.value) { input.value=''; latest.current.onChange(''); render(); }
      else input.blur();
      return;
    }
    if (e.isComposing) return;
    if ((e.key === 'ArrowDown' || e.key === 'ArrowUp') && list.length) {
      e.preventDefault();
      if (!open) { render(); return; }
      act = (act + (e.key === 'ArrowDown' ? 1 : -1) + list.length) % list.length;
      paint(false);
    } else if (e.key === 'Enter' && open && act >= 0) { e.preventDefault(); choose(act); }
  });
  function shortcut(e) {
    if ((e.metaKey || e.ctrlKey) && (e.key === 'k' || e.key === 'K')) { e.preventDefault(); input.focus({ preventScroll: true }); input.select(); }
  }
  document.addEventListener('keydown',shortcut);
  q('.u429-dd').addEventListener('mousedown', function (e) { e.preventDefault(); });
  lb.addEventListener('pointermove', function (e) {
    var o = e.target.closest('.u429-o');
    if (!o) return;
    var i = Array.prototype.indexOf.call(lb.children, o);
    if (i !== act) { act = i; paint(false); }
  });
  lb.addEventListener('click', function (e) { var o = e.target.closest('.u429-o'); if (o) choose(Array.prototype.indexOf.call(lb.children, o)); });
  root.addEventListener('focusout', function (e) { if (!root.contains(e.relatedTarget)) setOpen(false); });
  render();
  function outside(e){if(!root.contains(e.target))setOpen(false)}
  document.addEventListener('pointerdown',outside)
  sync.current=()=>{
    if(input.value!==latest.current.query){input.value=latest.current.query;setOpen(false)}
    if(root.classList.contains('is-open'))render()
  }
  return ()=>{document.removeEventListener('keydown',shortcut);document.removeEventListener('pointerdown',outside);box.replaceChildren()}
 },[en])
 useLayoutEffect(()=>sync.current(),[items,query])
 return <div className="searchSlot" ref={container}/>
}
