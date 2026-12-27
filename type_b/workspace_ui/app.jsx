import {Pace,Windows,Distribution,Accuracy} from './consumption'
import {Minutes} from './lucian/018'
import {BudgetMeter} from './lucian/299'
import {Disclosure} from './lucian/288'
import {TaskTabs, PanelMotion} from './lucian/039'
import {Seg} from './lucian/416'
import {Sidebar,Logo} from './lucian/417'
import {Search} from './lucian/429'
import {Switch} from './lucian/433'
import {Refresh} from './lucian/438'
import React,{useState,useLayoutEffect,useEffect,useRef,useMemo} from 'react'
import {createRoot} from 'react-dom/client'
import {AreaSparkline,LineSparkline,BarSparkline} from './bklit/sparkline'
const bridge=window.chrome.webview
let en=false
const t=(zh,english)=>en?english:zh
const send=(dest,extra={})=>bridge.postMessage({action:'workspace',dest,...extra})
const pad=x=>String(x).padStart(2,'0')
function stamp(sec,part='both'){
 if(!sec)return '—'
 const d=new Date(sec*1000),date=pad(d.getMonth()+1)+'/'+pad(d.getDate()),time=pad(d.getHours())+':'+pad(d.getMinutes())
 return part==='date'?date:part==='time'?time:date+' '+time
}
const pct=n=>n==null?'—':+n.toFixed(2)+'%'
const ink=p=>p.cycle===300?'var(--ice)':'var(--lav)'
const label=p=>p.cycle===300?t('5 小时','5 hours'):t('每周','Weekly')
const title=p=>p.cycle===300?t('近 5 小时','Last 5 hours'):t('近 7 天','Last 7 days')
const val=p=>p.unlimited?'∞':pct(p.value)
function Icon({name}){
 const d={arrow:'M5 12h14m-6-6 6 6-6 6',open:'M5 19 19 5M6 5h13v13',clock:'M12 7v5l3 2m6-2a9 9 0 1 1-18 0 9 9 0 1 1 18 0',
 search:'M19 19l-4-4m2-5a7 7 0 1 1-14 0 7 7 0 1 1 14 0',close:'M6 6l12 12M6 18 18 6',
 bars:'M5 19V9M12 19V4M19 19v-7',trend:'M3 17l6-7 5 3 7-9',bolt:'M13 2 4 14h7l-1 8 10-13h-8z',back:'M18 12H5l6 6m-6-6 6-6'}[name]
 return <svg aria-hidden="true" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round"><path d={d}/></svg>
}
function nearest(arr,x){
 let lo=0,hi=arr.length
 while(lo<hi){let mid=(lo+hi)>>1;if(arr[mid][0]<x)lo=mid+1;else hi=mid}
 return lo===0?0:lo===arr.length||x-arr[lo-1][0]<=arr[lo][0]-x?lo-1:lo
}
const valueOf=p=>p?.[1]??null
const normalized=(v,start,end)=>(v-start)/(end-start)
function useCursor(){
 const [at,update]=useState(null),[pinned,lock]=useState(false)
 return {at,pinned,move:x=>{if(!pinned)update(x)},set:x=>{update(x);lock(x!=null)},clear:()=>{update(null);lock(false)}}
}
function Chart({period:p,range:r,mode,cursor,height,pace=true,full=false,compact=false}){
 const {start,end,points,bars,drops,lines}=r
 const usage=mode==='usage',bar=mode!=='trend',color=ink(p),span=end-start
 const X=useMemo(()=>lines.map(d=>normalized(d[0],start,end)),[r])
 const bins=usage?drops:bars
 const plotRef=useRef(null),[width,setWidth]=useState(0)
 useLayoutEffect(()=>{
   if(!bar||compact)return
   const observer=new ResizeObserver(([box])=>setWidth(box.contentRect.width))
   observer.observe(plotRef.current)
   return ()=>observer.disconnect()
 },[bar,compact])
 const band=width/bins.length
 const barGap=compact?2:Math.max(3,band-Math.min(62,band*.68))
 const max=usage?Math.max(2,Math.ceil(Math.max(...drops)/2)*2):100
 const rows=bar?bins.map((v,i)=>v==null?null:usage?[start+i*span/bins.length,v]:v):points
 const empty=!rows.some(Boolean)
 const xPos=(i)=>bar?(i+.5)/rows.length:normalized(rows[i][0],start,end)
 const find=sec=>bar?Math.min(rows.length-1,Math.floor(normalized(sec,start,end)*rows.length)):nearest(points,sec)
 const focus=cursor.at
 const idx=empty||focus==null||focus<start||focus>end?-1:find(focus)
 const point=rows[idx]&&(!bar&&Math.abs(rows[idx][0]-focus)>1800?false:true)?rows[idx]:null
 const labelValue=v=>usage?+v.toFixed(2)+t(' 个百分点',' pp'):pct(v)
 function hover(e,click){
   const rect=e.currentTarget.getBoundingClientRect(),ratio=Math.max(0,Math.min(1,(e.clientX-rect.left)/rect.width))
   const i=find(start+span*ratio),row=rows[i]
   if(!row||(!bar&&Math.abs(xPos(i)-ratio)*rect.width>14)){if(click)cursor.clear();else cursor.move(null);return}
   if(click){if(cursor.pinned)cursor.clear();else cursor.set(row[0])}
   else cursor.move(row[0])
 }
 function keys(e){
   if(e.key==='Escape'){cursor.clear();e.stopPropagation();return}
   if(!['ArrowLeft','ArrowRight'].includes(e.key))return
   e.preventDefault()
   const delta=e.key==='ArrowLeft'?-1:1
   let i=idx<0?(delta>0?0:rows.length-1):idx+delta
   while(i>=0&&i<rows.length&&!rows[i])i+=delta
   if(rows[i])cursor.set(rows[i][0])
 }
 const ticks=full?[0,.25,.5,.75,1]:[0,.5,1]
 const common={padding:0,height,color,animate:false,dataTransitionDuration:0,interactive:false,yDomain:[0,max],
               'aria-label':title(p)+' '+(usage?t('观测消耗','Usage'):t('剩余额度','Remaining'))}
 const Line=full?LineSparkline:AreaSparkline
 return <div className={'graph '+(full?'full':'')} style={{'--series':color}}>
 <div ref={plotRef} className="plot" tabIndex={empty?-1:0} style={{height}} onPointerMove={e=>hover(e,false)}
  onPointerLeave={()=>cursor.move(null)} onClick={e=>hover(e,true)} onKeyDown={keys}>
 {ticks.map(f=><div key={f} className="grid" style={{bottom:f*100+'%'}}><span>{+(max*f).toFixed(2)}{usage?'':'%'}</span></div>)}
 {empty?<div className="emptyPlot">{t('暂无可比采样','No comparable samples')}</div>:<>
 {bar?<BarSparkline {...common} data={bins} dataKey={usage?x=>x:valueOf} barRadius={3} barGap={barGap}
 hoverTransition={false} hoverIndex={point?idx:null} dot={false} crosshair={false} inactiveOpacity={.44}/>:
 <Line {...common} data={lines} positions={X} curve="linear" strokeWidth={full?2.25:2} fillOpacity={.23} endDot={true} dataKey={valueOf} showHighlight={false}/>}
 {bar&&bins.map((b,i)=>rows[i]?.[1]===0&&<i key={i} className="zero" style={{width:band?Math.max(1,band-barGap)+'px':65/bins.length+'%',left:100*xPos(i)+'%'}}/>)}
 {!bar&&pace&&<svg className="pace" viewBox="0 0 100 100" preserveAspectRatio="none">{r.pace.map(([a,b,d],i)=>b>a&&<path key={i} d={'M'+100*normalized(a,start,end)+' '+100*(1-(d-a)/p.cycle/60)+' L'+100*normalized(b,start,end)+' '+100*(1-(d-b)/p.cycle/60)} strokeDasharray="4 4" stroke="var(--dim)" strokeWidth="1.25" vectorEffect="non-scaling-stroke"/>)}</svg>}
 {r.resets.map(a=><b key={a} className="reset" style={{left:100*normalized(a,start,end)+'%'}}/>)}
 {!bar&&lines.map((row,i)=>row[1]!=null&&lines[i-1]?.[1]==null&&lines[i+1]?.[1]==null&&<i key={i} className="dot" style={{left:X[i]*100+'%',bottom:row[1]+'%'}}/>)}
 {point&&<><div className="hair" style={{left:xPos(idx)*100+'%'}}><i className="dot" style={{bottom:point[1]/max*100+'%'}}/></div>
 <div className={'read '+(xPos(idx)>.5?'left':'right')}>{stamp(point[0])} <b>{labelValue(point[1])}</b>{full&&point[2]&&<small>{t('重置','Reset')} {stamp(point[2])}</small>}</div></>}
 </>}
 </div>
 <div className="axis">{Array.from({length:full?5:4},(_,i)=>{const sec=start+i*span/(full?4:3);return <span key={i}>{stamp(sec,span>86400?'date':'time')}</span>})}</div>
 </div>
}
function Legend({mode,pace=true}){
 return <div className="legend">{mode==='trend'?<>{pace&&<span className="dashed">{t('匀速参考','Pace')}</span>}<span className="gold">{t('额度重置','Reset')}</span></>:mode==='bars'?t('每段最后读数','Last reading per interval'):t('观测降幅 · 百分点','Observed drops · pp')}<span>{t('缺样留白','Gaps are missing data')}</span></div>
}
function useWindow(s){
 const [choice,pick]=useState(s.initialCycle)
 const p=s.periods.find(x=>x.cycle===choice)||s.periods.find(x=>x.cycle===10080&&x.value!=null)||s.periods.find(x=>x.cycle===300&&x.value!=null)||s.periods[0]
 return [p,pick]
}
function Drawer({s}){
 const [p,pick]=useWindow(s)
 return <main className="drawer">
 <div className="line"><h2>{t('消耗趋势','Usage trend')}</h2><Windows s={s} p={p} pick={pick} t={t}/></div>
 <div className="drawerStatus" style={{'--accent':ink(p)}}>
 <div className="line"><h3><i className="key"/>{label(p)+t('额度剩余',' remaining')}</h3><b className="amount">{val(p)}</b></div>
 <Pace s={s} p={p} t={t}/>
 {p.reset&&<small>{stamp(p.reset)} {t('重置','reset')}</small>}</div>
 <Distribution key={p.cycle} p={p} compact t={t}/>
 <div className="runway"><small>{t('近期每小时消耗','Recent hourly use')}</small><b>{p.speed==null?'—':p.speed.toFixed(2)+t(' 个百分点',' pp')}</b></div>
 {p.value!=null&&<p>{t('本机历史估算 · ','Local estimate · ')}{p.estimate}</p>}
 <button className="jump" onClick={()=>send('history',{cycle:p.cycle})}>{t('查看消耗与预测','Usage & forecasts')} <Icon name="arrow"/></button></main>
}
function History({s}){
 const [p,pick]=useWindow(s),[days,range]=useState(s.initialCycle===300?1:7)
 const [pace,ref]=useState(true),c=useCursor()
 const r=p.ranges[days*86400],daily=days===7
 const today=p.usage.days.rows.at(-1).value
 const spent=p.cycle===10080&&s.budget&&p.value!=null?s.budget.used:null
 return <main className="history" style={{'--accent':ink(p)}}>
 <div className="line controls">
 <Windows s={s} p={p} pick={v=>{pick(v);c.clear()}} t={t}/>
 <Seg items={[[7,t('近 7 日','7 days')],[1,t('近 24 小时','24 hours')]]} value={days} onChange={v=>{range(v);c.clear()}} label={t('区间','Range')}/>
 </div>
 <section className="historyBody">
 <small className="sourceNote">{t('按本机记录的账号额度估算','Estimated from local quota readings')} · {stamp(s.observed)}</small>
 <PanelMotion chart id="plot-panel" choice={s.periods.indexOf(p)*2+(daily?0:1)}>
 <Distribution key={p.cycle+'-'+days} p={p} daily={daily} t={t}/>
 </PanelMotion>
 {daily&&spent!=null&&spent>=0&&today!=null&&today!==spent&&<p className="diff">{t('今日首笔读数与当前相差 ','Change since the first reading today ')}{spent}{t(' 个百分点，可归入具体时段的降幅共 ',' pp. Drops observed within comparable intervals ')}{+today.toFixed(2)}{t(' 个百分点。',' pp.')}</p>}
 <div className="forecastPair">
 <section><h3>{label(p)+t('额度剩余 ',' remaining ')}<b>{val(p)}</b></h3>
 <p>{p.estimate}</p>
 {p.reset&&<p>{t('下次重置 ','Next reset ')}{stamp(p.reset)}</p>}
 {p.speed!=null&&<p>{t('近期每小时消耗 ','Recent hourly use ')}{p.speed.toFixed(2)+t(' 个百分点',' pp')}</p>}
 </section><Accuracy p={p} t={t}/></div>
 <details className="raw"><summary>{t('查看剩余额度原始曲线','Inspect balance readings')}</summary>
 <div className="line"><small>{daily?t('过去 168 小时','Last 168 hours'):t('过去 24 小时','Last 24 hours')}</small><Switch label={t("参考线","Pace")} checked={pace} onChange={ref}/></div>
 <Chart period={p} range={r} mode="trend" cursor={c} full height={158} pace={pace}/>
 <Legend mode="trend" pace={pace}/>
 </details></section></main>
}

const states={working:['运行中','Running'],interaction:['待处理','Needs you'],completed:['已完成','Done'],failed:['失败','Failed'],interrupted:['已中断','Stopped']}
const stateName=id=>t(...(states[id]||['未知','Unknown']))
function clock(start,now){
 const seconds=Math.max(0,Math.floor(now-start))
 return (seconds>=3600?Math.floor(seconds/3600)+':':'')+pad(Math.floor(seconds/60)%60)+':'+pad(seconds%60)
}
function Monitor({s}){
 const starting=s.monitor==='checking'
 const checked=s.checked&&new Date(s.checked*1000)
 const when=checked?stamp(s.checked,'time')+':'+pad(checked.getSeconds()):''
 return <div className={'monitorLine '+(s.connected?'online':starting?'checking':'paused')}>
  <div role="status">
   <span><i className="key"/>{s.connected?t('本机 Codex 已连接','Local Codex connected'):s.monitorText}</span>
   {!starting&&!s.connected&&<small>{t('实时任务暂停，自动重试中。账号额度单独更新。','Live tasks paused. Retrying automatically. Quota updates separately.')}</small>}
  </div>
  {!starting&&<div className="monitorActions">
   {when&&<small>{t('上次检测 ','Checked ')}{when}</small>}
   {!s.connected&&<button className="link" onClick={()=>send('recheck')}>{t('重新检测','Retry')}</button>}
  </div>}
 </div>
}
function ContextUsage({s,full=false}){
 const rows=s.contexts||[],count=s.nearCount||0
 const tokens=n=>n<1000?String(n):Number((n/1000).toFixed(1))+'K'
 const caption=!rows.length?t('暂无本机读数','No local readings'):count?
   t(count+' 条接近压缩',count+' near compaction'):t('暂无临近压缩','All clear')
 const heading=<><span>{t('上下文','Context')}</span><b>{caption}</b></>
 const contents=rows.map((r,index)=>{
   const name=r.title||t('本机会话','Local chat')
   const left=r.margin?t('距预计压缩约 ','~')+tokens(r.margin)+t('',' to compaction'):t('已达预计压缩点','At estimate')
   const usage=t('已用 ','Used ')+tokens(r.used)+' / '+tokens(r.capacity)+' · '+t('余 ','')+tokens(r.capacity-r.used)+t('',' left')
   return <button className={'ctxEntry'+(r.near?' near':'')} key={index} title={name+' · '+t('打开对话','Open chat')}
     onClick={()=>send('context',{index,rev:s.rev})}>
     <span><strong>{name}</strong><small>{full&&stamp(r.at)+' · '}{usage}</small></span>
     <span><b>{t('剩余 ','')}{r.left}%{t('',' left')}</b><small>{left}</small></span><Icon name="open"/>
   </button>
 })
 return full?<details className={'ctxBlock'+(count?' alert':'')}>
   <summary>{heading}<small>{t('本机估算','Local estimates')} · {rows.length}</small></summary>
   <p>{t('按距离预计压缩点的 Token 数排序。窗口剩余量包含系统预留空间，实际压缩时间可能提前或延后。','Recent chats by estimated tokens until compaction. The window includes reserved space. Actual timing may vary.')}</p>
   {contents}</details>:<div className={'ctxBlock'+(count?' alert':'')}>
   <button className="ctxHead" onClick={()=>send('tasks')}>{heading}<small>{t('本机估算','Local estimate')} <Icon name="arrow"/></small></button>
   {count>0&&contents[0]}</div>
}
function Tasks({s,brief=false}){
 const [search,setSearch]=useState(''),[filter,setFilter]=useState('all')
 const [now,setNow]=useState(s.now)
 useEffect(()=>{setNow(s.now);const id=setInterval(()=>setNow(n=>n+1),1000);return ()=>clearInterval(id)},[s.now])
 const categories=[['all',t('全部','All')],['interaction',stateName('interaction')],['working',stateName('working')],['completed',stateName('completed')],['issues',t('异常','Issues')]]
 const query=search.trim().toLowerCase()
 const match=s.tasks.map((task,index)=>({...task,index})).filter(x=>[x.title,x.project,x.model].join(' ').toLowerCase().includes(query))
 const accept=(x,k)=>k==='all'||k===x.status||k==='issues'&&['failed','interrupted'].includes(x.status)
 const [more,setMore]=useState(false)
 const matches=match.filter(x=>accept(x,filter))
 const list=matches
 const suggestions=useMemo(()=>s.tasks.map(x=>['doc',x.title,[x.project,x.model].filter(Boolean).join(' · ')]),[s.tasks])

 const counts=categories.map(([id,name])=>[id,name,match.filter(x=>accept(x,id)).length])
 const [expanded,expand]=useState(null)
 const rows=<>
 {s.approval&&<p className="attention">{t('等待授权 · 点击桌宠返回 Codex','Approval pending · Click the companion to return to Codex')}</p>}
 {list.length>0?<div role="table" className="table" aria-label={t('本机任务','Local tasks')}>
 <div className="task head" role="row">{[t('任务与项目','Task and project'),t('状态','Status'),t('开始时间','Started'),t('耗时','Duration'),t('对话','Chat')].map(v=><span role="columnheader" key={v}>{v}</span>)}</div>
 {list.map((task,i)=>{
   const key=task.index+'-'+task.started+'-'+task.title
   const open=expanded===key
   return <div inert={brief&&!more&&i>=4} style={{transitionDelay:(Math.min(i,4)*45)+'ms'}} className={'task'+(brief?'':' u039-row')+(open?' expanded':'')} role="row" key={key}>
   <button role="cell" className="summary" aria-expanded={open} title={task.title} onClick={()=>expand(open?null:key)}>
    <b>{task.title}</b><small>{task.project||t('未知项目','Unknown project')}　·　{task.model||'Codex'}</small></button>
   <span role="cell" className={'state '+task.status}><i/>{stateName(task.status)}</span>
   <time role="cell">{stamp(task.started)}</time>
   <time role="cell">{['working','interaction'].includes(task.status)&&task.started?clock(task.started,now):task.duration}</time>
   <button title={t('打开对话','Open chat')} aria-label={t('打开 ','Open ')+task.title} className="open" onClick={()=>send('task',{index:task.index,rev:s.rev})}><Icon name="open"/></button>
 </div>})}</div>:!s.connected&&!s.tasks.length?null:<div className="empty"><Icon name="search"/><h3>{!s.tasks.length?t('暂无任务','No recent tasks'):t('没有匹配的任务','No matching tasks')}</h3>
 {(filter!=='all'||search)&&<button className="link" onClick={()=>{setSearch('');setFilter('all')}}>{t('清除筛选并查看 ','Clear filters · ')+s.tasks.length+t(' 项任务',' tasks')}</button>}</div>}
 </>
 return <section className="tasks">
 {brief?<><div className="line"><h2>{t('本机最近任务','Recent local tasks')}</h2><button className="link" onClick={()=>send('tasks')}>{t('任务中心','Task center')}<Icon name="arrow"/></button></div>
 {!s.connected&&<Monitor s={s}/>}
 {matches.length>4?<Disclosure label={t('再看 '+(matches.length-4)+' 项','Show '+(matches.length-4)+' more')} alternate={t('收起','Show less')} open={more} onChange={setMore}>{rows}</Disclosure>:rows}</>:
 <><div className="line"><Search en={en} query={search} items={suggestions} onChange={setSearch}/>
 </div><Monitor s={s}/><ContextUsage s={s} full/>
 <TaskTabs items={counts} label={t('任务状态','Status')} value={filter} onChange={v=>{setFilter(v);expand(null)}}>{rows}</TaskTabs></>}
 </section>
}
function Overview({s}){
 return <main><div className="line top">
 <div className="group"><b>{s.plan?'ChatGPT '+s.plan.charAt(0).toUpperCase()+s.plan.slice(1):'Codex'}</b>
 <small className={s.error?'failed':''}>{t('账号额度 · ','Account quota · ')}{s.error?t('更新失败','Update failed'):s.source==='live'?t('已更新','Updated'):s.source==='cache'?t('缓存','Cached'):s.source==='local'?t('本机','Local'):t('等待读数','Awaiting data')} · {stamp(s.observed)}</small></div>
 <button className="primary" onClick={()=>send('analytics')}>{t('详细分析','Analytics')}<Icon name="arrow"/></button></div>
 <section className="overview">
 <div className="periods">{s.periods.map(p=><article key={p.cycle} className="window" style={{'--accent':ink(p)}}>
 <div className="line"><h3><i className="key"/>{label(p)+t('额度剩余',' remaining')}</h3>
 <button className="link" onClick={()=>send('history',{cycle:p.cycle})}>{t("消耗明细","Usage")}<Icon name="open"/></button></div>
 <strong>{val(p)}</strong><Pace s={s} p={p} t={t}/>
 <footer><Icon name="clock"/>{p.unlimited?t('无需重置','No reset'):stamp(p.reset)+t(' 重置',' reset')}</footer>
 </article>)}</div>
 <div className="meta"><span>{t('今日还可用','Today left')} <b>{s.budget?s.budget.left+t(' 个百分点',' pp'):'—'}</b></span>
 {s.budget&&s.periods[0].value!=null&&<span>{t('已用 / 日预算','Used / budget')} <b>{s.budget.used} / {s.budget.amount}</b></span>}
 <span>{t('留存目标','Reserve')} <b>{s.budget?pct(s.budget.target):'—'}</b></span>
 <span>{t('重置卡','Credits')} <b>{s.credits??'—'}</b></span>
 {s.expiry?<span>{t('最早到期','Expires')} <b>{stamp(s.expiry)}</b></span>:s.credits>0&&<span>{t('暂无到期时间','Expiry unavailable')}</span>}</div>
 </section>
 <ContextUsage s={s}/><Tasks s={s} brief/></main>
}
function Settings({s}){
 const opt=s.settings
 function choice(key,label,items){
   return <div className="setting"><span>{label}</span><Seg items={items} value={opt[key]} label={label} onChange={value=>send('preference',{key,value})}/></div>
 }
 function toggle(key,label,invert=false){
   return <div className="setting"><Switch label={label} checked={!!opt[key]!==invert} onChange={next=>send('preference',{key,value:next!==invert})}/></div>
 }
 return <main className="settings">
 <h3>{t('外观与语言','Appearance & language')}</h3>
 {choice('theme',t('主题','Theme'),[['dark',t('深色','Dark')],['light',t('浅色','Light')]])}
 {choice('language',t('语言','Language'),[['zh','简体中文'],['en','English']])}
 <h3>{t('任务栏与通知','Tray & notifications')}</h3>
 {choice('tray_mode',t('托盘显示','Tray icon'),[['dual',t('双环','Dual')],['short',t('5 小时','5 hours')],['weekly',t('每周','Weekly')],['auto',t('自动最低','Lowest')],['logo','Logo']])}
 {choice('tray_tip',t('双环悬停提示','Tray tooltip'),[['custom',t('星环浮层','Pulse')],['native',t('系统文字','System')]])}
 {toggle('quiet',t('低额度通知','Low quota alerts'),true)}
 {choice('context_lead',t('预计压缩前提醒 · Token','Before compaction · tokens'),[[0,t('关闭','Off')],[10000,'10K'],[20000,'20K'],[30000,'30K']])}
 {choice('unlimited_if_missing',t('未返回周额度时显示','Missing weekly limit'),[[false,t('未知','Unknown')],[true,t('无限（手动）','Unlimited (manual)')]])}
 <h3>{t('桌面伙伴','Companion')}</h3>
 {toggle('pet_visible',t('显示桌宠','Show companion'))}
 {toggle('focus',t('专注模式 · 隐藏状态胶囊','Focus · Hide status'))}
 {toggle('reduced',t('减少动效','Reduce motion'))}
 <button className="link" onClick={()=>send('companion')}>{t('动作预览与行为设置','Motion & behavior')} <Icon name="arrow"/></button>
 <footer className="credits"><span>Quota Pulse v1.0.2-r5</span><span>{t('角色原设计','Character design')} · ZipZipPipe</span><span>{t('设计与开发','Designed & developed by')} · <b>Myerscode1</b></span></footer>
 </main>
}
function NativeSlot({s}){
 const box=useRef(null)
 useLayoutEffect(()=>{
  if(s.demo)return
  let last=''
  function report(){
   const rect=box.current.getBoundingClientRect(),rail=document.querySelector('.u417-sb').getBoundingClientRect()
   const msg={page:s.page,visible:rect.left>=rail.right-.5&&rect.width>0&&rect.height>0,
    x:rect.left/innerWidth,y:rect.top/innerHeight,w:rect.width/innerWidth,h:rect.height/innerHeight}
   const key=JSON.stringify(msg)
   if(key!==last){last=key;send('slot',msg)}
  }
  const ro=new ResizeObserver(report)
  ro.observe(box.current);ro.observe(document.querySelector('.u417-sb'))
  window.addEventListener('resize',report)
  report()
  return ()=>{ro.disconnect();window.removeEventListener('resize',report)}
 },[s.page])
 if(s.demo&&s.page==='analytics')return <iframe className="boardSlot" title={t('用量分析','Analytics')} src={'usage.html?'+(s.plan==='pro'?'pro&':'')+'theme='+s.theme}/>
 return <div ref={box} className={s.page==='analytics'?'boardSlot':'petSlot'}>{s.demo&&s.poster&&<img src={s.poster} alt=""/>}</div>
}
function Companion({s}){
 const tiles=useRef([])
 if(s.motions)tiles.current=s.motions
 const active=tiles.current.find(item=>item.id===s.preview)
 const play=key=>send('motion',{key})
 const set=key=>value=>send('preference',{key,value})
 const toggle=(key,label)=><div className="setting"><Switch label={label} checked={s.settings[key]} onChange={set(key)}/></div>
 return <main className="companionPane">
  <section className="petStage">
   <div className="line"><h2>{active?.label||t('动作预览','Preview')}</h2>
   {s.preview==='idle'&&!s.reduced&&!s.demo&&<button className="link" onClick={()=>play('pat')}>{t('摸头演示','Pet demo')}</button>}</div>
   <NativeSlot s={s}/><p>{active?.note}</p>
  </section>
  <div className="petControls">
   <div className="line"><h2>{t('动作预览','Motions')}</h2><small>{s.demo?t('静态示意','Still previews'):t('再次点击可重播','Click again to replay')}</small></div>
   <div className="tiles">{tiles.current.map(m=><button key={m.id} onClick={()=>play(m.id)} aria-pressed={m.id===s.preview}>
    <img alt="" src={'data:image/png;base64,'+m.img}/>{m.label}</button>)}</div>
   <h2>{t('桌宠行为','Behavior')}</h2>
   {toggle('pet_visible',t('显示桌宠','Show companion'))}
   {toggle('sleep',t('空闲时入睡','Sleep when idle'))}
   <div className="setting duration"><span>{t('入睡等待（分钟）','Delay (min)')}</span><Minutes en={en} value={s.settings.idle_minutes} disabled={!s.settings.sleep} onChange={set('idle_minutes')}/></div>
   {toggle('roam',t('空闲时自主移动','Roam when idle'))}
   {toggle('focus',t('专注模式 · 隐藏状态栏','Focus mode · Hide status bar'))}
   {toggle('reduced',t('减少动画','Reduce motion'))}
  </div>
 </main>
}
function Orbit({s}){
 const primary=s.periods.find(p=>p.cycle===300&&p.value!=null)||s.periods[0]
 return <svg className="orbit" viewBox="0 0 200 200" aria-hidden="true">
  {Array.from({length:60},(_,n)=><path key={n} stroke="var(--border)" transform={'rotate('+n*6+' 100 100)'} d={'M100 0v'+(n%5?3:6)}/>)}
  {s.periods.map((p,i)=>{
   const r=i?57:81
   return <g key={p.cycle}>
    <circle cx="100" cy="100" r={r} strokeWidth="9" stroke="var(--border)" fill="none"/>
    {p.value>0&&<circle cx="100" cy="100" r={r} stroke={p.value<=10?'var(--rose)':ink(p)} fill="none" strokeWidth="9" strokeLinecap="round" transform="rotate(-90 100 100)" pathLength="100" strokeDasharray={p.value+' 100'}/>}
    {p.marker!=null&&!p.unlimited&&p.value!=null&&<g transform={'rotate('+p.marker*360+' 100 100) translate(100 '+(100-r)+')'}>
     <path d="M0 -8V7" stroke="var(--surface)" strokeWidth="4"/><path fill="var(--amber)" d="M0 7.5 -1 4.5 -.8 -8 -4 -9.5 -.9 -10.5 0 -14 1 -10.5 4 -9.5 1 -8 1 4.5Z"/>
    </g>}
   </g>
  })}
  <text x="100" y="107" textAnchor="middle" fill="var(--fg)" fontSize={val(primary).length>5?20:26} fontWeight="600">{val(primary)}</text>
 </svg>
}
function Quick({s}){
 const checking=s.monitor==='checking',absent=s.monitor==='no_host'
 const state=s.approval?t('等待授权','Approval'):s.pending?t('待确认 ','Waiting ')+s.pending:checking?t('连接中…','Checking…'):absent?t('等待 Codex','No Codex'):!s.connected?t('监控暂停','Paused'):s.working?t('运行中 · ','Running · ')+s.working:t('已连接 · 空闲','Idle')
 const status=s.approval||s.pending?'var(--amber)':checking||absent?'var(--dim)':!s.connected?'var(--rose)':'var(--green)'
 const week=s.periods.find(p=>p.cycle===10080)
 const drag=phase=>e=>{
  if(s.demo)return
  if(phase==='start'){
   if(e.button!==0||e.target.closest('button'))return
   e.currentTarget.setPointerCapture(e.pointerId)
  }else if(phase==='move'&&!e.currentTarget.hasPointerCapture(e.pointerId))return
  send('drag',{phase})
 }
 const src={live:t('实时','Live'),cache:t('缓存','Cache'),local:t('本地','Local')}
 const stacked=s.stacked&&s.expanded
 return <div className={'quickShell'+(s.expanded?'':' folded')+(s.stacked?' stacked':'')}>
  {s.expanded&&!stacked&&<div className="quickPlots"><Drawer s={s}/></div>}
  <aside className="quickPane">
   <header className="quickHead" onPointerDown={drag('start')} onPointerMove={drag('move')} onLostPointerCapture={drag('end')}>
    <b><Logo state={s.logo}/>Quota Pulse</b>
    <button className="monitorBadge" style={{color:status}} onClick={()=>send('tasks')} title={s.monitorText||t('查看本机任务','View local tasks')}>{state}</button>
    <Refresh busy={s.busy} failed={s.error||s.source!=='live'} en={en} reduced={s.reduced} refresh={()=>send('refresh')}/>
    <button className="gear" aria-label={t('设置','Settings')} title={t('设置','Settings')} onClick={()=>send('settings')}>
     <svg viewBox="0 0 24 24" width="18" fill="none" stroke="currentColor" strokeWidth="1.7"><path d="m10 3 4 0 1 2 2 1 2-.2 2 3-1 2v2l1 2-2 3-2-.2-2 1-1 2h-4l-1-2-2-1-2 .2-2-3 1-2v-2L3 9l2-3 2 .2 2-1Z"/><circle cx="12" cy="12" r="3"/></svg>
    </button>
   </header>
   <div className="quickTitle line"><h2>{s.plan?'ChatGPT':'Codex'} <span>{s.plan||''}</span></h2>
    <button className="link expand" aria-expanded={s.expanded} onClick={()=>send('expand')}><Icon name="trend"/>{s.expanded?t('收起趋势','Hide trends'):t('展开趋势','Show trends')}</button>
   </div>
   {stacked?<div className="quickPlots"><Drawer s={s}/></div>:<>
   <div className="quotaFace"><Orbit s={s}/><div>
    {[...s.periods].reverse().map(p=>{
      const mins=p.reset?Math.ceil((p.reset-s.now)/60):0
      return <button key={p.cycle} onClick={()=>send('history',{cycle:p.cycle})} title={p.estimate}>
       <span>{label(p)}{t('剩余',' left')} <b style={{color:ink(p)}}>{val(p)}</b></span>
       <small>{p.reset?stamp(p.reset)+t(' 重置',' reset'):p.estimate}</small>
       {mins>0&&<small>{t('还剩 ','In ')+(mins>=1440?Math.floor(mins/1440)+t(' 天 ','d '):'')+(mins%1440>=60?Math.floor(mins%1440/60)+t(' 小时 ','h '):'')+(mins%60?mins%60+t(' 分','m'):'')}</small>}
       {s.periods.length===1&&p.reset&&<small>{p.estimate}</small>}
      </button>})}</div></div>
   <BudgetMeter budget={s.budget} period={week} now={s.now} en={en} edit={()=>send('analytics')}/>
   <ContextUsage s={s}/>
   <details className="credits"><summary><span>{t('重置卡','Reset credits')} <b>{s.credits??'—'}</b></span><small>{s.expiry?t('最近到期 ','Next expiry ')+stamp(s.expiry):s.credits>0?t('暂无到期时间','Expiry unavailable'):t('到期明细','Expiry dates')}</small></summary>
    <p>{s.expires.map(x=>stamp(x)).join(' · ')||t('暂无到期时间','Expiry unavailable')}</p></details>
   </>}
   <nav>{[['overview',t('总览','Overview')],['tasks',t('任务中心','Tasks')+(s.pending?' · '+s.pending:'')],['analytics',t('详细分析','Analytics')]].map(([key,text])=><button key={key} onClick={()=>send(key)}>{text}{key==='analytics'&&<Icon name="arrow"/>}</button>)}</nav>
   <footer>{t('账号额度 · ','Account quota · ')}{src[s.source]||t('暂无数据','No data')} · {stamp(s.observed)}{s.error&&<span className="failed">{t('更新失败','Update failed')}</span>}</footer>
  </aside>
 </div>
}
function App({s}){
 useLayoutEffect(()=>{bridge.postMessage({action:'painted',page:s.page})},[s.page])
 if(s.page==='quick')return <Quick s={s}/>
 if(s.page==='drawer')return <Drawer s={s}/>
 const pages={overview:t('总览','Overview'),tasks:t('任务中心','Tasks'),analytics:t('用量分析','Analytics'),settings:t('设置','Settings'),companion:t('桌面伙伴','Companion'),quick:t('快捷面板','Quick panel')}
 const active=s.page==='history'?'analytics':s.page
 return <div className="workspace">
 <Sidebar logo={s.logo} pages={pages} page={active} en={en} count={s.pending} compact={window.innerWidth<860} navigate={id=>send(id)}/>
 <div className="workbody" key={active}>
 <header className="workhead"><h1>{pages[active]}</h1>
 {active==='analytics'&&<Seg label={t('分析视图','Analytics view')} items={[[ 'analytics',t('仪表盘','Dashboard')],['history',t('消耗与预测','Usage & forecasts')]]} value={s.page} onChange={v=>{if(v!==s.page)send(v)}}/>}
 {s.error&&<small className="failed" role="status">{t('刷新失败','Refresh failed')}</small>}
 <Refresh busy={s.busy} failed={s.error||s.source!=='live'} en={en} reduced={s.reduced} refresh={()=>send('refresh')}/></header>
 {s.page==='analytics'?<NativeSlot s={s}/>:s.page==='companion'?<Companion s={s}/>:s.page==='settings'?<Settings s={s}/>:s.page==='history'?<History s={s}/>:s.page==='tasks'?<main><Tasks s={s}/></main>:<Overview s={s}/>}
 </div></div>
}
const root=createRoot(document.getElementById('root'))
const fail=()=>bridge.postMessage({action:'failed'})
window.addEventListener('error',fail)
window.addEventListener('keydown',e=>{
 if(e.key==='Escape'&&!e.defaultPrevented&&!e.repeat&&!e.isComposing)send('escape')
})
bridge.addEventListener('message',({data:s})=>{
 en=s.en
 document.documentElement.lang=en?'en':'zh-CN'
 document.body.dataset.theme=s.theme
 document.body.dataset.page=s.page
 document.body.dataset.reduced=String(!!s.reduced)
 root.render(<App key={s.session??0} s={s}/>)
})
