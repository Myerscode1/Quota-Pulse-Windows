function preview(){
 clearTimeout(timer);const x=current(),label=limits[scope].label;
 $('notice').textContent=reached()?label+'当前剩余 '+x.value+'%，已达到 '+x.threshold+'% 提醒条件。':label+'剩余'+(short()?'低于':'不超过')+x.threshold+'% 时达到提醒条件。';
 $('toast').hidden=false;timer=setTimeout(()=>$('toast').hidden=true,4100);
}
function stopNotice(){$('toast').hidden=true}
function setValue(value,custom=true){
 if(!Number.isFinite(value))return;
 const before=reached();stopNotice();current().threshold=clamp(value);current().manual=custom;draw();save();
 
}
function endEdit(accept){
 if(input.hidden)return;
 const value=input.valueAsNumber;input.hidden=true;$('value').hidden=false;
 if(accept&&Number.isFinite(value)&&value!==current().threshold)setValue(value);
}
$('value').onclick=()=>{
 if(drag)return;
 input.hidden=false;$('value').hidden=true;input.value=current().threshold;input.focus();input.select()
};
input.onblur=()=>endEdit(true);
input.onkeydown=e=>{if(['Escape','Enter'].includes(e.key)){e.preventDefault();endEdit(e.key==='Enter');$('value').focus()}};
$('auto').onclick=()=>setValue(limits[scope].default,false);
$('enableNotice').onclick=()=>{
 if(!current()||drag)return;
 const key=short()?'shortEnabled':'weekEnabled';
 data[key]=!data[key];draw();
 bridge.postMessage({action:'save',period:scope,cycle:current().cycle,day:data.day,session:data.session,enabled:data[key]});
};
$('trial').onclick=preview;$('dismiss').onclick=stopNotice;
function switchTo(next){scope=next;stopNotice();draw()}
for(const el of all('[data-scope]'))el.onclick=()=>{if(!drag)switchTo(el.dataset.scope)};
function keys(e,s){
 if(drag)return;
 const {step,min,max}=limits[s],n=periods[s].threshold;
 const values={Home:min,End:max,ArrowRight:n+step,ArrowUp:n+step,ArrowLeft:n-step,ArrowDown:n-step,PageUp:n+step*10,PageDown:n-step*10};
 if(Object.hasOwn(values,e.key)){e.preventDefault();scope=s;setValue(values[e.key])}
}
for(const [s,item] of Object.entries(limits)){
 item.handle.onkeydown=e=>keys(e,s);
 item.handle.onfocus=()=>{if(!drag&&s!==scope)switchTo(s)}
}
ruler.onkeydown=e=>keys(e,scope);
function polar(e){
 const r=dial.getBoundingClientRect(),x=e.clientX-r.left-r.width/2,y=e.clientY-r.top-r.height/2;
 return {radius:Math.hypot(x,y)*248/r.width,angle:(Math.atan2(x,-y)*50/Math.PI+100)%100};
}
const delta=(a,b)=>((a-b+150)%100)-50;
function begin(e,host,s,extra){
 e.preventDefault();endEdit(true);scope=s;stopNotice();
 drag={id:e.pointerId,host,initial:current().threshold,manual:current().manual,wasDue:reached(),...extra};
 host.setPointerCapture(e.pointerId);
 (host===ruler?ruler:limits[s].handle).focus({preventScroll:true});
 ruler.classList.toggle('moving',host===ruler);draw()
}
function moveValue(n){
 current().threshold=clamp(n);
 current().manual=drag.initial!==current().threshold||drag.manual;
 draw()
}
dial.onpointerdown=e=>{
 if(e.button!==0||drag||!e.isPrimary)return;
 const {radius,angle}=polar(e);
 const hit=marker.contains(e.target)?'week':$('shortMarker').contains(e.target)?'short':null;
 const s=hit||(dual()&&radius<85?'short':'week');
 if(!hit&&(radius<(s==='week'?85:65)||radius>122))return;
 if(!periods[s])return;
 const pos=s==='short'&&angle<.5?100:angle;
 if(!hit&&pos>limits[s].max)return;
 const raw=hit?periods[s].threshold:pos;
 begin(e,dial,s,{angle,raw});if(!hit)moveValue(raw)
};
dial.onpointermove=e=>{
 if(drag?.id!==e.pointerId||drag.host!==dial)return;
 const {radius,angle}=polar(e);if(radius<38)return;
 drag.raw+=delta(angle,drag.angle);drag.angle=angle;moveValue(drag.raw)
};
ruler.onpointerdown=e=>{
 if(e.button!==0||drag||!e.isPrimary)return;
 begin(e,ruler,scope,{start:e.clientX,moved:false})
};
ruler.onpointermove=e=>{
 if(drag?.id!==e.pointerId||drag.host!==ruler)return;
 const dx=drag.start-e.clientX;
 if(!drag.moved&&Math.abs(dx)<3)return;
 drag.moved=true;
 moveValue(drag.initial+Math.round(dx/unit())*limits[scope].step)
};
function finish(cancel){
 if(!drag)return;
 const old=drag;drag=null;
 if(old.host.hasPointerCapture(old.id))old.host.releasePointerCapture(old.id);
 ruler.classList.remove('moving');
 if(cancel){current().threshold=old.initial;current().manual=old.manual}
 else if(current().threshold!==old.initial){save()}
 draw()
}
for(const host of [dial,ruler]){
 host.onpointerup=e=>{
  if(drag?.id!==e.pointerId||drag.host!==host)return;
  if(host===ruler&&!drag.moved){
    const r=ruler.getBoundingClientRect();
    moveValue(drag.initial+Math.round((e.clientX-r.left-r.width/2)/unit())*limits[scope].step)
  }
  finish(false)
 };
 host.onpointercancel=host.onlostpointercapture=e=>{if(drag?.id===e.pointerId&&drag.host===host)finish(true)}
}
window.addEventListener('blur',()=>finish(true));
document.addEventListener('keydown',e=>{if(e.key==='Escape'){finish(true);stopNotice();unTip()}});
new ResizeObserver(drawScale).observe(ruler);

function update(next){
 const changed=data&&(data.session!==next.session||data.live!==next.live||
   data.weekly?.cycle!==next.weekly?.cycle||data.short?.cycle!==next.short?.cycle);
 if(changed){
   queued=null;endEdit(false);finish(true);stopNotice();unTip();$('info').close();scope='week';picked=pinned=null;
 }
 if(drag||!input.hidden){queued=next;return}
 data=next;stamp=data.day;last=data.sources?.hoursLocal.at?.slice(-5)||data.time.slice(11,16);
 document.body.dataset.logo=data.logo||'normal';
 document.body.dataset.theme=data.theme==='light'?'light':'dark';
 $('dashboard').hidden=false;
 $('plan').textContent=data.plan?'ChatGPT '+data.plan.charAt(0).toUpperCase()+data.plan.slice(1):'Codex';
 $('asof').textContent=(data.live?'账号额度更新 ':data.observed?'账号额度缓存 ':'等待账号额度')+data.observed;
 const w=data.weekly,s=data.short,b=data.budget;
 periods.week=data.live&&w&&b?{...w,threshold:b.target,manual:b.manual}:null;
 periods.short=data.live&&s?{...s,threshold:data.shortLimit,manual:data.shortLimit!==20}:null;
 if(!current())scope=periods.week?'week':periods.short?'short':'week';
 if(b){
   limits.week.max=round(b.opening-.1);
   limits.week.default=Math.max(0,round(b.opening-Math.max(.1,round(b.opening/b.days))));
   marker.setAttribute('aria-valuemax',limits.week.max);
 }
 const labels=Object.entries(data.sources||{}).map(([key,src])=>{
   const name=key==='tokens'?'账号 Token':'本机活动';
   if(!src.at)return name+(src.loading?' 读取中':' 暂不可用');
   return name+(src.cached?' 缓存 ':' 更新 ')+src.at.slice(-5)
 });
 if(!data.live)labels.push('额度未更新，暂不可调整');
 if(data.quiet)labels.push('提醒已静音');
 if(!data.weekEnabled&&w)labels.push('今日提醒已关闭');
 if(!data.shortEnabled&&s)labels.push('5 小时提醒已关闭');
 $('footNote').textContent=labels.join('　·　');
 if(!data.hoursLocal)series='tokens';
 draw();delete $('chips').dataset.span;trend();heatmap();
 if(data.error){$('notice').textContent='设置未保存，请检查额度周期或刷新后重试';$('toast').hidden=false;clearTimeout(timer);timer=setTimeout(stopNotice,4000)}
 bridge.postMessage({action:'painted', mode:data.mode,days:Object.keys(data.tokens||{}).length,cells:$('matrix').querySelectorAll('button').length});
}
bridge.addEventListener('message',e=>{queued=null;update(e.data)});
setInterval(()=>{if(queued&&!drag&&input.hidden){const next=queued;queued=null;update(next)}},250);
window.addEventListener('error',()=>bridge.postMessage({action:'failed'}));
$('history').onclick=()=>bridge.postMessage({action:'history'});
