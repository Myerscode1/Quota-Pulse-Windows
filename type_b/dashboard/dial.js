'use strict';
const bridge=window.chrome.webview;
let data,stamp,last,scope='week',drag=null,timer,queued=null;
const $=id=>document.getElementById(id), all=s=>[...document.querySelectorAll(s)],fmt=n=>n.toLocaleString('en-US'),pad=n=>String(n).padStart(2,'0'),sum=vs=>vs.reduce((a,b)=>a+b,0);
const tag=(d)=>d.slice(5).replace('-','/'),mdate=d=>Number(d.slice(5,7))+' 月 '+Number(d.slice(8,10))+' 日';
const day=i=>new Date(Date.parse(stamp)+i*86400000).toISOString().slice(0,10),dayName=d=>'周'+'日一二三四五六'[new Date(d).getUTCDay()];
const defs={bars:'M4 20V11M10 20V4M16 20V8M22 20V15',line:'M2 18L9 10L14 14L22 5',color:'M3 3H10V10H3ZM14 3H21V10H14ZM3 14H10V21H3ZM14 14H21V21H14Z',number:'M10 3L6 21M18 3L14 21M4 9H22M2 15H20',clock:'M12 3a9 9 0 1 1-.01 0M12 7V12L16 14',ring:'M12 2a10 10 0 1 1-.01 0M12 6a6 6 0 1 1-.01 0',info:'M12 2a10 10 0 1 1-.01 0M12 11V16M12 7V7.6',db:'M3 6C3 1 21 1 21 6S3 11 3 6V18C3 23 21 23 21 18V6M3 12C3 17 21 17 21 12',pulse:'M2 13H7L11 4L15 20L18 13H22'};
const icon=(k,n=16)=>'<svg aria-hidden="true" viewBox="0 0 24 24" width="'+n+'" height="'+n+'" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round"><path d="'+defs[k]+'"/></svg>';
$('sourceBtn').insertAdjacentHTML('afterbegin',icon('info',14));
all('.shape button').forEach(b=>{b.innerHTML=icon(b.dataset.type||b.dataset.heat);b.title=b.ariaLabel});
let span=7,metric='messages',type='bars',heat='color',pinned=null,picked=null;
function mark(name,chosen){all('[data-'+name+']').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset[name])===String(chosen)))}
function tip(el,html){const t=$('tip'),r=el.getBoundingClientRect();t.innerHTML=html;t.hidden=false;t.style.left=Math.max(6,Math.min(innerWidth-t.offsetWidth-6,(r.left+r.right-t.offsetWidth)/2))+'px';t.style.top=(r.top>t.offsetHeight+12?r.top-t.offsetHeight-7:r.bottom+6)+'px'}
function unTip(){$('tip').hidden=true}
const run=()=>Array.from({length:span},(_,i)=>{const d=day(i-span+1);return {d,v:data.tokens?.[d]??null}});

let series='tokens';
const daily=k=>Array.from({length:7},(_,i)=>sum(data.hoursLocal[k].slice(i*24,i*24+24)));
function seriesDays(){return series==='tokens'?run():daily(series).map((v,i)=>({d:day(i-6),v}))}


const dial=$('dial'),marker=$('marker'),input=$('target'),ruler=$('ruler');
const quota=document.querySelector('.quota');
const round=n=>Math.round(n*10)/10;
const periods={};
const limits={
 week:{min:0,max:0,step:.1,default:0,label:'周额度',radius:110,handle:marker},
 short:{min:1,max:100,step:1,default:20,label:'5 小时',radius:74,handle:$('shortMarker')}
};
const current=()=>periods[scope],short=()=>scope==='short',dual=()=>!!periods.short;
function clamp(n){
 const spec=limits[scope];return Math.min(spec.max,Math.max(spec.min,short()?Math.round(n):round(n)))
}
function save(){
 bridge.postMessage({action:'save',period:scope,cycle:current().cycle,day:data.day,session:data.session,
                     target:!short()&&!current().manual?null:current().threshold});
}
function reached(){const x=current();return short()?x.value<x.threshold:x.value<=x.threshold}
$('tiny').src=$('pet').src;
const ticks=Array.from({length:100},(_,i)=>'<path d="M124 12v'+(i%5?3:7)+'" transform="rotate('+i*3.6+' 124 124)" stroke="var(--dim)" opacity="'+(i%5?.38:.85)+'"/>').join('');
function ring(id,r,width,ink){
 const parts=' r="'+r+'" cx="124" cy="124" fill="none" transform="rotate(-90 124 124)" pathLength="100" stroke-width="'+width+'"';
 return '<circle'+parts+' stroke="#282b3a" stroke-dasharray=".75 .25"/><circle'+parts+' id="'+id+'" stroke="var(--'+ink+')"/>';
}
function segments(id,pct){
 const n=Math.floor(pct),tail=Math.min(.75,pct-n);
 $(id).setAttribute('stroke-dasharray','.75 .25 '.repeat(n)+tail+' 101');
}
$('rings').innerHTML=ticks+ring('outer',94,12,'primary')+ring('daily',76,10,'secondary')+
 '<circle cx="124" cy="124" r="64" fill="none" stroke="#393c52" stroke-width=".8"/>'+
 '<g id="pointer"><path d="M124 17V41" stroke="#151321" stroke-width="5"/><path d="M124 17V41" stroke="var(--gold)" stroke-width="2.4"/><path d="M120 39H128L124 43Z" fill="var(--gold)"/></g>';


function pointer(s){
 const spec=limits[s],item=periods[s],el=spec.handle;
 el.hidden=!item;if(!item)return;
 const a=item.threshold*Math.PI/50;
 el.style.left=(50+spec.radius*Math.sin(a)/2.48)+'%';
 el.style.top=(50-spec.radius*Math.cos(a)/2.48)+'%';
 el.setAttribute('aria-valuenow',item.threshold);
 el.setAttribute('aria-valuetext',spec.label+'剩余'+(s==='week'?'不超过':'低于')+item.threshold+'% 时提醒');
 el.title=spec.label+'提醒 · '+item.threshold+'%';
}
function unit(){return short()?Math.max(12,ruler.clientWidth/26):Math.max(6,ruler.clientWidth/52)}
function drawScale(){
 const w=ruler.clientWidth,h=ruler.clientHeight,space=unit(),spec=limits[scope];
 if(!w||!current())return;
 const center=Math.round(current().threshold/spec.step),extent=Math.ceil(w/space/2);
 let ticks='';
 for(let k=center-extent;k<=center+extent;k++){
  const n=round(k*spec.step);if(n<spec.min||n>spec.max)continue;
  const x=w/2+(k-center)*space,major=k%(short()?5:10)===0,edge=n===spec.min||n===spec.max;
  const mark=major||edge;
  const height=mark?17:k%5===0?11:7;
  ticks+='<path d="M'+x+' 22v-'+height+'" stroke="var(--dim)" opacity="'+(mark?.9:.48)+'"/>';
  if(mark&&x>=18&&x<=w-18&&(!edge||major||Math.abs(k-Math.floor(k/10)*10)*space>=32))
    ticks+='<text text-anchor="middle" x="'+x+'" y="38" fill="'+(k===center?'currentColor':'var(--dim)')+'" font-size="11" font-family="Consolas, monospace">'+n+'%</text>';
 }
 $('ticks').innerHTML=ticks;
}

function draw(){
 const w=data.weekly,s=data.short,plan=data.budget,week=periods.week,x=current();
 const goal=week?.threshold,amount=x?.threshold;
 const left=week?Math.max(0,round(week.value-goal)):0;
 const inner=week?Math.min(100,100*left/Math.max(.1,plan.opening-goal)):0;
 mark('scope',scope);quota.classList.toggle('dual',!!s&&!!w);quota.dataset.active=scope;
 $('weekly').hidden=!week;$('hourly').hidden=!periods.short;
 $('shortLine').hidden=!s;$('weekTime').hidden=!w||!s;
 $('budgetLine').hidden=!week;
 $('estimateLine').hidden=!!s&&!!w&&!!week;
 $('estimate').textContent=data.estimate||'暂无估算';
 $('weekName').textContent=s||!w?'周额度剩余':'周额度重置';
 $('reset').textContent=w?(s?w.value+'%':w.reset):data.unlimited?'无限':'暂无读数';
 $('weekTime').textContent=w?w.reset+' 重置':'';
 if(s){
  $('hourLeft').textContent=s.value+'%';$('hourReset').textContent=s.reset+' 重置';
  $('hourMark').textContent='< '+data.shortLimit+'%';
 }
 if(week)$('weekMark').textContent='≤ '+goal+'%';
 $('inner').innerHTML=Math.round(inner)+'% <span>· '+left+' 个百分点</span>';
 segments('outer',w?.value??0);segments('daily',s?s.value:inner);
 $('pointer').style.display=week?'':'none';
 if(week)$('pointer').setAttribute('transform','rotate('+goal*3.6+' 124 124)');
 pointer('week');pointer('short');
 const editing=!!drag;
 dial.classList.toggle('drag',editing);
 $('alarm').hidden=!x;
 if(!x){
  dial.querySelector('.readout small').textContent=w?'周额度剩余':s?'5 小时剩余':'额度';
  $('remaining').textContent=w?w.value+'%':s?s.value+'%':data.unlimited?'∞':'—';
  $('spent').textContent=data.live?'暂无提醒点':'等待更新';
  return
 }
 const spec=limits[scope];
 const formatted=amount.toFixed(short()?0:1);
 dial.querySelector('.readout small').textContent=spec.label+(editing?'提醒点':'剩余');
 $('remaining').innerHTML=(editing?formatted:x.value)+'<span>%</span>';

 $('spent').textContent=editing?'当前剩余 '+x.value+'%':'已用 '+round(100-x.value)+'%';
 $('hourMark').textContent=periods.short?'< '+periods.short.threshold+'%':'';
 
 $('value').textContent=formatted+'%';
 $('value').setAttribute('aria-label','输入'+spec.label+'提醒点，当前 '+formatted+'%');
 input.min=spec.min;input.max=spec.max;input.step=spec.step;
 const enabled=short()?data.shortEnabled:data.weekEnabled;
 const toggle=$('enableNotice');
 toggle.setAttribute('aria-checked',String(enabled));
 toggle.setAttribute('aria-label',spec.label+'白龙提醒');
 toggle.querySelector('span').textContent=enabled?'开':'关';
 toggle.title=spec.label+'白龙提醒'+(enabled?'已开启':'已关闭')+(data.quiet?' · 全局已静音':'');
 $('settingLabel').textContent=short()?'剩余低于':'剩余不超过';
 $('auto').textContent=x.manual?(short()?'恢复默认':'恢复自动'):(short()?'默认值':'自动估算');
 $('auto').disabled=!x.manual;
 $('guide').classList.toggle('due',reached());
 $('guide').textContent=reached()?'当前剩余 '+x.value+'%，已达到提醒点':short()?(x.value===amount?'再减少即触发提醒':'距提醒线 '+round(x.value-amount)+' 个百分点'):'今天还可用 '+left+' 个百分点';
 $('tipText').textContent=editing?'松开确定 · Esc 取消':data.quiet?'全局已静音':!enabled?'此项提醒已关闭':'横拖刻度 · 点击数值输入';
 for(const [k,v] of Object.entries({label:spec.label+'提醒刻度尺',valuemin:spec.min,valuemax:spec.max,valuenow:amount,valuetext:formatted+'%'}))ruler.setAttribute('aria-'+k,v);
 drawScale();
}
