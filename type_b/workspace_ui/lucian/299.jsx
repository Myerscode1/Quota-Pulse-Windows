// <!-- Lucian UX/UI Prompt #299 · MIT License (c) 2026 Seokwoooo · https://lucianlabs.dev/uxui-prompt/#299 -->
import {useState} from 'react'

// One actual daily budget. Stripes stop at midnight or the weekly reset, whichever comes first.
export function BudgetMeter({budget,period,now,en,edit}){
 const [fc,toggle]=useState(false)
 const t=(a,b)=>en?b:a
 const limit=budget?.amount,valid=limit>0&&period?.value!=null&&budget.used!=null
 const used=valid?budget.used:0
 const ratio=valid?used/limit:0,p=Math.min(1,ratio)
 const remaining=valid?limit-used:0
 const midnight=new Date(now*1000)
 midnight.setHours(24,0,0,0)
 const end=Math.min(+midnight/1000,period?.reset||Infinity)
 const forecast=valid&&period.speed!=null&&end>now?Math.max(0,period.speed)*(end-now)/3600:null
 const over=forecast!=null&&forecast>remaining
 const pp=forecast==null?p:Math.min(1,p+forecast/limit)
 const unit=t(' 个百分点',' pp')
 const hint=forecast==null?t('样本不足，暂无法预测','Not enough samples'):(over?t('预计超出 ','Projected over '):t('预计余下 ','Projected left '))+Math.abs(remaining-forecast).toFixed(1)+unit
 const usage=t('已用 ','Used ')+Math.round(ratio*100)+'%'
 const balance=remaining<0?t('已超出 ','Over by ')+Number((-remaining).toFixed(1))+unit
  :remaining===0?t('已达今日预算','Daily budget reached')
  :t('还可用 ','Left ')+budget.left.toFixed(1)+unit+t(' · 留存 ',' · Keep ')+budget.target+'%'
 return <section className={'ux u299'+(p>=.8?' is-warn':'')+(fc?' is-fc':'')}>
  <div className="u299-hd"><div><b>{t('今日预算','Daily budget')}</b></div>
   <button type="button" className="u299-fc" role="switch" title={t('按近期速度估算至午夜或周额度重置，以较早者为准','Recent pace until midnight or weekly reset, whichever comes first')} aria-checked={fc} onClick={()=>toggle(!fc)}>{t('预测','Forecast')}<i aria-hidden="true"/></button>
  </div>
  <div className="u299-ls"><button type="button" className="u299-rw" onClick={edit}>
   <span className="u299-tp"><span className="u299-nm">{valid?t('已用 / 预算','Used / budget'):t('预算暂不可用','Budget unavailable')}</span>
    <span><b>{valid?used+' / '+limit+unit:'—'}</b></span></span>
   <span className="u299-tr" role="meter" aria-label={t('今日预算已用','Daily budget used')} aria-valuemin={0} aria-valuemax={100} aria-valuenow={valid?Math.round(p*100):undefined} aria-valuetext={valid?usage:undefined}>
    <span className={'u299-fl'+(p>=1?' is-max':p>=.8?' is-hi':'')} style={{width:p*100+'%'}}/>
    <span className="u299-fx" style={{left:p*100+'%',width:(pp-p)*100+'%','--c':over?'var(--rose)':'var(--ux-accent)'}}/>
    <span className="u299-lm" aria-hidden="true"/>
    {valid&&<span className="u299-tt" style={{left:Math.min(86,Math.max(14,p*100))+'%'}}>{usage}</span>}
   </span>
   <span className="u299-tp"><span role="status" style={{color:fc&&over?'var(--rose)':p>=.8?'var(--amber)':undefined}}>
   {fc?hint:valid?balance:t('等待周额度数据','Awaiting weekly quota')}</span>
   <span>{t('调整提醒','Edit alert')} ↗</span></span>
  </button></div>
 </section>
}
