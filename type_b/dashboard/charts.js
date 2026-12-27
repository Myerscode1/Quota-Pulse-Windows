function trend(){
 if(!data)return;
 const days=seriesDays(),nums=days.filter(e=>e.v!==null),peak=Math.max(...nums.map(e=>e.v)),pi=days.findIndex(e=>e.v===peak),token=series==='tokens',bars=type==='bars';
 const unit=token?' Token':fields[series][1]+fields[series][0],val=v=>v===null?'未返回':fmt(v)+unit;
 const magnitude=10**Math.floor(Math.log10(Math.max(1,peak/3)));
 const tick=Math.max(1,Math.ceil(peak/3/magnitude)*magnitude);
 const short=v=>token&&v>=1e6?+(v/1e6).toFixed(2)+'M':token&&v>=1000?+(v/1000).toFixed(1)+'K':v;
 const total=run().some(r=>r.v!==null)?fmt(sum(run().map(r=>r.v??0))):'—';
 const chips=[['tokens','账号 Token',total],['messages','本机消息',data.hoursLocal?sum(data.hoursLocal.messages):'—'],['plugins','本机插件调用',data.hoursLocal?sum(data.hoursLocal.plugins):'—']];
 const html=chips.map(([id,label,n])=>'<button '+(id!=='tokens'&&!data.hoursLocal?'disabled ':'')+'data-series="'+id+'" title="'+label+' · '+(id==='tokens'?span:7)+' 天"><small>'+label+(span===30&&id!=='tokens'?' · 7天':'')+'</small><b>'+n+'</b></button>').join('');
 if($('chips').dataset.span!==String(span)){$('chips').innerHTML=html;$('chips').dataset.span=span}
 mark('series',series);
 const month=document.querySelector('[data-span="30"]');month.disabled=!token;month.title=token?'近 30 天':'本机只有近 7 天快照';
 $('note').innerHTML=(span!==nums.length?'缺少数据 '+(span-nums.length)+' 天　':'')+(bars?'<i style="display:inline-block;width:8px;height:8px;background:var(--secondary);margin-right:5px"></i>':'<i class="dashmark"></i>')+'今日未结束';
 const host=$('chart');host.classList.toggle('empty',!nums.length);
 if(!nums.length){host.textContent=data.sources?.tokens.loading?'正在读取账号 Token…':'所选时段暂无 Token 记录';$('trendRead').textContent='';$('note').textContent='';mark('span',span);mark('type',type);return}
 const w=host.clientWidth,h=host.clientHeight,l=w<420?34:45,r=5,base=h-23,top=23,step=(w-l-r)/span,x=i=>l+step*(i+.5),y=v=>base-v/(3*tick)*(base-top),bw=Math.min(48,step*.60);
 let svg='<svg viewBox="0 0 '+w+' '+h+'" aria-hidden="true"><defs><linearGradient id="wash" gradientUnits="userSpaceOnUse" x1="0" y1="'+top+'" x2="0" y2="'+base+'"><stop stop-color="var(--primary)" stop-opacity=".19"/><stop offset="1" stop-color="var(--primary)" stop-opacity=".01"/></linearGradient><pattern id="slash" width="5" height="5" patternUnits="userSpaceOnUse" patternTransform="rotate(35)"><path stroke="var(--primary)" stroke-width="1.25" d="M0 0V5"/></pattern></defs>';

 for(let m=0;m<=3;m++)svg+='<path stroke="var(--grid)" d="M'+l+' '+y(m*tick)+'H'+(w-r)+'"/><text x="'+(l-7)+'" y="'+(y(m*tick)+4)+'" text-anchor="end">'+short(m*tick)+'</text>';
 days.forEach(({d,v},i)=>{
  if(v===null)svg+='<rect x="'+(x(i)-step/2)+'" y="'+top+'" width="'+step+'" height="'+(base-top)+'" fill="url(#slash)" opacity="'+(v===null?.19:.07)+'"/>';
  if(v===null)return;
  if(bars){
   const height=v?Math.max(1,base-y(v)):0;
   const box=' class="bar'+i+'" x="'+(x(i)-bw/2)+'" y="'+(base-height)+'" width="'+bw+'" height="'+height+'" rx="'+(1)+'"';
   svg+='<rect'+box+' fill="'+(i===span-1?'var(--secondary)':'var(--primary)')+'" opacity="'+(i===pi?1:i===span-1?.80:.42)+'"/>';
   if(i!==pi&&i!==span-1)svg+='<rect'+box+' fill="url(#slash)" opacity=".58"/>';
  }else{
   const lastPt=days[i-1]?.v;
   if(lastPt!=null){
    const segment='M'+x(i-1)+' '+y(lastPt)+'L'+x(i)+' '+y(v);
    if(i!==span-1)svg+='<path d="'+segment+' V'+base+' H'+x(i-1)+'Z" fill="url(#wash)"/>';
    svg+='<path d="'+segment+'" stroke="var(--primary)" stroke-width="2.35" stroke-linecap="round" '+(i===span-1?'stroke-dasharray="4 5"':'')+'/>';
   }
  }
 });
 let lx=-100;
 days.forEach(({d,v},i)=>{
  if(!bars&&v!==null)svg+='<circle cx="'+x(i)+'" cy="'+y(v)+'" r="'+(i===pi?4.6:span===7?3.2:2.4)+'" stroke="var(--primary)" stroke-width="2" fill="var(--panel)"/>';
  if(i===pi)svg+='<text class="annotation" text-anchor="middle" x="'+Math.max(l+14,Math.min(w-30,x(i)))+'" y="'+(y(v)-12)+'">'+short(v)+'</text>';
  if(i===span-1||x(i)-lx>(span===7?34:68)&&Math.min(w-17,x(span-1))-x(i)>34){lx=x(i);svg+='<text text-anchor="middle" x="'+Math.min(w-17,x(i))+'" y="'+(h-3)+'">'+tag(d)+'</text>'}
 });
 host.classList.toggle('bars',bars);host.innerHTML=svg+'</svg>'+days.map(({v,d},i)=>'<button aria-label="'+d+' '+val(v)+'" style="left:'+(x(i)-step/2)+'px;width:'+step+'px">'+(v!==null?'<i style="top:'+y(v)+'px"></i>':'')+'</button>').join('');
 function read(i){const {v,d}=days[i??pi];$('trendRead').innerHTML=(i===null?'峰值　':'')+tag(d)+'　<b>'+val(v)+'</b>'+(d===stamp?' · 当日未结束':'');[...host.children].forEach((b,j)=>b.classList.toggle('active',j===1+picked&&picked!==null))}
 all('#chart button').forEach((b,i)=>{
  const {v,d}=days[i];
  const show=()=>{read(i);if(bars)host.querySelectorAll('rect.bar'+i).forEach(el=>el.style.opacity='1');tip(b,mdate(d)+(d===stamp?' · 当日未结束':'')+'<br><b>'+val(v)+'</b>')};
  b.onmouseenter=b.onfocus=show;b.onclick=()=>{picked=picked===i?null:i;read(picked);unTip()};b.onmouseleave=b.onblur=()=>{unTip();read(picked);host.querySelectorAll('rect.bar'+i).forEach(el=>el.style.opacity='')};
 });read(picked);mark('span',span);mark('type',type)
}

const fields={messages:['用户消息','条'],plugins:['插件调用','次'],tools:['MCP 工具','次']};
const currentHour=()=>144+Number(last.slice(0,2));
const timeLabel=i=>tag(day(Math.floor(i/24)-6))+'　'+pad(i%24)+':00–'+(i===currentHour()?last:pad(i%24+1)+':00');
const color=n=>'color-mix(in srgb,var(--primary) '+[0,20,40,60,80,100][n]+'%,var(--empty))';
function heatmap(){
 if(!data.hoursLocal){
  $('matrix').textContent='';$('hread').textContent=data.sources?.hoursLocal.loading?'正在读取本机记录…':'暂无可核对的本机活动记录';$('scale').textContent='';return
 }
 const host=$('matrix'),a=data.hoursLocal[metric],max=Math.max(...a),pi=a.indexOf(max),[name,unit]=fields[metric],nums=heat==='number';
 
 const totals=daily(metric);
 let html='<span class="axis" style="text-align:left">日期</span>'+Array.from({length:24},(_,i)=>'<span class="axis">'+(i%3===0?pad(i):'')+'</span>').join('')+'<span class="axis" style="text-align:right">合计</span>';
 for(let d=0;d<7;d++){
  const date=day(d-6);html+='<span class="d">'+tag(date)+' <span>'+dayName(date)+'</span></span>';
  for(let j=0;j<24;j++){
   const i=d*24+j,v=a[i],lev=max?Math.ceil(v/max*5):0;
   const ink=data.theme==='light'?(lev<4?'#111223':'#fff'):(lev<3?'#fff':'#101314');
   if(i>currentHour()){
    html+='<button disabled aria-label="'+timeLabel(i)+' 尚未到达" style="opacity:.25;background:var(--empty)"></button>';
    continue
   }
   html+='<button aria-label="'+timeLabel(i)+' '+v+unit+name+'" class="'+(i===currentHour()?'today':'')+'" style="background:'+color(lev)+';color:'+ink+'">'+(nums?v:'')+'</button>'
  }

  html+='<span class="total"><i><u style="width:'+totals[d]*100/Math.max(1,...totals)+'%"></u></i>'+totals[d]+'</span>';
 }
 host.classList.toggle('numbers',nums);host.innerHTML=html;
 $('scale').innerHTML='0 '+Array.from({length:6},(_,i)=>'<i style="background:'+color(i)+'"></i>').join('')+' '+max;
 const bs=all('#matrix button');
 function read(i){
  const slot=i??pi;
  $('hread').innerHTML='合计 <b>'+sum(a)+' '+unit+'</b>　·　'+(i===null&&max?'峰值　':'')+timeLabel(slot)+'　<b>'+a[slot]+' '+unit+name+'</b>';
  bs.forEach((b,k)=>{b.classList.toggle('active',k===pinned);b.tabIndex=k===(pinned??pi)?0:-1});
 }
 bs.forEach((b,i)=>{
  if(b.disabled)return;
  b.onmouseenter=b.onfocus=()=>{read(i);tip(b,timeLabel(i)+'<br><b>'+a[i]+' '+unit+name+'</b>')};
  b.onmouseleave=b.onblur=()=>{unTip();read(pinned)};
  b.onclick=()=>{pinned=pinned===i?null:i;read(pinned);unTip()};
  b.onkeydown=e=>{const n={ArrowLeft:-1,ArrowRight:1,ArrowDown:24,ArrowUp:-24}[e.key];if(n){e.preventDefault();bs[i+n]?.focus()}}
 });read(pinned);
 mark('heat',heat);mark('metric',metric)
}
