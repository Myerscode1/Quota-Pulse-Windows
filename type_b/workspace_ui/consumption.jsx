import {useState,useRef,useLayoutEffect} from 'react'
import {BarSparkline} from './bklit/sparkline'
import {Seg} from './lucian/416'

const num=x=>+x.toFixed(2)
const pad=x=>String(x).padStart(2,'0')
function date(sec,day){
 const d=new Date(sec*1000)
 return day?pad(d.getMonth()+1)+'/'+pad(d.getDate()):pad(d.getHours())+':'+pad(d.getMinutes())
}
function span(sec,t){
 return sec>=3600?+(sec/3600).toFixed(1)+t(' 小时',' h'):sec>0&&sec<60?t('不足 1 分钟','< 1 min'):Math.round(sec/60)+t(' 分钟',' min')
}

export function Pace({s,p,t}){
 const rate=p.value!=null&&p.reset&&!p.unlimited?Math.max(0,Math.min(100,100*(p.reset-s.now)/(p.cycle*60))):null
 if(rate==null)return <p className="progressHint">{p.estimate}</p>
 const delta=+(p.value-rate).toFixed(1)
 return <div className="paceCompare">
 <div className="line"><small>{t('匀速应余 ','Even pace ')}{+rate.toFixed(1)}%</small>
 <b style={{color:delta<0?'var(--amber)':'var(--green)'}}>{delta===0?t('与匀速持平','On pace'):
   (delta<0?t('少 ','Behind by '):t('多 ','Ahead by '))+Math.abs(delta)+t(' 个百分点',' pp')}</b></div>
 <div className="paceTrack" aria-hidden="true"><div style={{width:p.value+'%'}}/><i style={{left:rate+'%'}}/></div>
 </div>
}
export function Windows({s,p,pick,t}){
 if(s.periods.length===1)return null
 return <Seg items={s.periods.map(x=>[x.cycle,x.cycle===300?t('5 小时','5 hours'):t('每周','Weekly')])} value={p.cycle} onChange={pick} label={t('额度周期','Window')}/>
}

export function Distribution({p,daily=false,compact=false,t}){
 const group=daily?p.usage.days:p.usage.hours
 const {rows,total,seconds,breaks,unplaced}=group
 const [hover,select]=useState(null),[locked,pin]=useState(null)
 const idx=locked??hover??rows.length-1
 const box=useRef(null),[width,set]=useState(0)
 useLayoutEffect(()=>{
  const obs=new ResizeObserver(([entry])=>set(entry.contentRect.width))
  obs.observe(box.current)
  return ()=>obs.disconnect()
 },[])
 const pp=t(' 个百分点',' pp')
 const row=rows[idx],columns=rows.length,narrow=width<520
 const gap=Math.max(1,Math.min(daily?26:10,width/columns*(daily?.32:.28)))
 const max=Math.max(1,...rows.map(x=>x.value??0))*1.26
 const describe=r=>(daily?date(r.start,true):date(r.start)+' – '+date(r.end))+' · '+
   (r.value==null?t('无可比读数','No comparable readings'):num(r.value)+pp)+' · '+t('可比 ','Covered ')+span(r.seconds,t)
 function keys(e,i){
  if(e.key==='Escape'){pin(null);select(null);e.stopPropagation();return}
  const dest={ArrowRight:i+1,ArrowLeft:i-1,Home:0,End:columns-1}[e.key]
  if(dest==null)return
  e.preventDefault()
  const next=Math.max(0,Math.min(columns-1,dest))
  pin(null);select(next);box.current.querySelectorAll('button')[next].focus()
 }
 return <section className={'distribution'+(compact?' mini':'')} style={{'--n':columns,'--series-color':p.cycle===300?'var(--ice)':'var(--lav)'}}>
  <div className="line"><h3>{daily?t('近 7 日观测消耗','Observed · 7 days'):t('近 24 小时观测消耗','Observed · 24 hours')}</h3>
   <b>{total==null?'—':num(total)+pp}</b></div>
  <div className={'volPlot plot'+(daily?' byDay':'')} ref={box} onPointerLeave={()=>select(null)}>
   {total!=null&&<BarSparkline data={rows.map(r=>r.value)} dataKey={x=>x} yDomain={[0,max]} height={compact?108:166} padding={0}
    animate={false} dataTransitionDuration={0} interactive={false} hoverIndex={idx} hoverTransition={false} dot={false} crosshair={false}
    inactiveOpacity={.68} color="var(--series-color)" barRadius={3} barGap={gap}/>}
   {total==null&&<p className="emptyPlot">{t('暂无可比较的采样','Waiting for comparable readings')}</p>}
   <div className="volCols">{rows.map((r,i)=><button key={i} aria-label={describe(r)} aria-pressed={locked===i} data-active={idx===i}
    tabIndex={i===idx?0:-1} onPointerEnter={()=>select(i)} onFocus={()=>select(i)} onBlur={()=>select(null)}
    onClick={()=>pin(locked===i?null:i)} onKeyDown={e=>keys(e,i)}>
    <b style={{bottom:100*(r.value??0)/max+'%'}}>{r.value==null?'–':narrow&&!daily&&r.value>9&&idx!==i?'':num(r.value)}</b>
    <span>{daily?date(r.start,true):i%(narrow?6:4)===0?date(r.start).slice(0,2)+t('时','h'):''}
    {daily&&<small>{r.seconds?span(r.seconds,t):t('未覆盖','No data')}</small>}</span>
   </button>)}</div>
  </div>
  <div className="volRead" aria-live="polite">{describe(row)}</div>
  <p>{t('累计可比时长 ','Comparable coverage ')}{span(seconds,t)}{breaks>0&&t(' · 长间隔 ',' · Long gaps ')+breaks+t(' 段','')}</p>
  {unplaced>0&&<p>{t('另有 ','Another ')}{num(unplaced)}{t(' 个百分点发生在长间隔内，未分配到柱图。',' pp across long gaps, excluded from bars.')}</p>}
  <p>{compact?t('横杠表示缺样，0 表示观测到零消耗。','Dash = missing, 0 = no drop.'):
  t('按读到降幅的时间计入。跨重置或相隔超过 1 小时的读数不计入柱图。横杠表示缺样，0 表示未见下降。','Drops are counted when observed. Resets and gaps over 1 hour are excluded. Dash = missing, 0 = no drop.')}</p>
 </section>
}

export function Accuracy({p,t}){
 const {count,mae,reference}=p.score
 return <section className="accuracy">
 <h3>{t('30 分钟预测回测','30-minute forecast accuracy')}</h3>
 {count>0&&mae!=null?<><p>{count}{t(' 次回测 · 平均绝对误差 ',' holdouts · Mean absolute error ')}<b>{mae.toFixed(2)}{t(' 个百分点',' pp')}</b></p>
 {reference!=null&&<p>{t('同一批时段内，若假定剩余额度不变，平均误差为 ','Assuming no change over the same intervals, error was ')}{reference.toFixed(2)}{t(' 个百分点。',' pp.')}</p>}
 <p>{t('基于近 7 天的可比样本，仅评价未来半小时。','Comparable samples from the past 7 days. Applies only to the next half hour.')}</p></>:
 <p>{t('暂无可比较的半小时预测和实际读数。','No matched forecasts and readings yet.')}</p>}
 </section>
}
