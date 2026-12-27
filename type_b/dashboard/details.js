function details(k){
 const dialog=$('info');
 $('dialogTitle').textContent={sources:'数据说明',budget:'额度与提醒',days:series==='tokens'?'每日 Token 明细':'本机每日活动'}[k];
 const table=(headers,rows)=>'<table><thead><tr>'+headers.map(n=>'<th>'+n+'</th>').join('')+'</tr></thead><tbody>'+rows.map(r=>'<tr>'+r.map(n=>'<td>'+n+'</td>').join('')+'</tr>').join('')+'</tbody></table>';
 let html='';
 if(k==='days'&&series!=='tokens')html='<p>按本地时间统计，末日只计至 '+last+'。插件调用已包含在 MCP 工具内。</p>'+table(['日期','用户消息','插件调用','MCP 工具'],seriesDays().map(({d},i)=>[d,...Object.keys(fields).map(key=>daily(key)[i])]).reverse());
 if(k==='days'&&series==='tokens')html='<p>日期沿用官方记录。缺少读数的日期不计入合计。</p>'+table(['日期','Token','占已记录总量'],run().reverse().map(({d,v})=>[d+(d===stamp?' · 未结束':''),v===null?'—':fmt(v),v===null?'—':(100*v/Math.max(1,sum(run().map(r=>r.v||0)))).toFixed(2)+'%']))+(run().some(r=>r.v!==null)?'<p>共 '+fmt(sum(run().map(r=>r.v||0)))+' Token</p>':'');
 
 if(k==='sources')html='<h3>账号额度与 Token</h3><p>ChatGPT 表示登录账号的套餐。Codex 是读取额度和使用记录的客户端。额度来自 Codex CLI 的 account/rateLimits/read，按实际窗口时长显示。Token 来自 account/usage/read，按返回日期汇总。缺样不计为零，今天的数据可能尚未完整。</p><h3>本机 Codex 活动</h3><p>任务、消息、插件调用和热力图只覆盖本机记录。活动统计按当前用户和账号筛选近 7 日记录，以本地时间分组，排除自动审查。插件调用仅统计带插件标识的 MCP 调用，已计入 MCP 工具总数。可用时长根据本机记录的额度变化估算。</p>';
 if(k==='budget'){
  const b=data.budget;
  if(data.weekly)html+='<h3>外环 · 周额度</h3><p>剩余 '+data.weekly.value+'%，重置时间 '+data.weekly.reset+'。</p>';
  if(data.short)html+='<h3>内环 · 5 小时</h3><p>剩余 '+data.short.value+'%，重置时间 '+data.short.reset+'。低于 '+data.shortLimit+'% 时达到提醒条件。</p>';
  if(b)html+='<h3>今日预算</h3><p>今日首个周额度读数 '+b.opening+'%，按 '+b.days+' 天分配。今天'+(b.manual?'手动设为':'自动分配')+' '+b.amount+' 个百分点，周额度剩余不超过 '+b.target+'% 时达到提醒条件。手动预算仅当天有效。</p>';
  html+='<p>拖动指针或下方刻度，点击数字可精确输入。切换周额度或 5 小时后，可在提醒值旁单独开关白龙提醒。全局静音在设置中更改。预计时长来自近期额度采样。</p>';
 }
 $('body').innerHTML=html;dialog.showModal();dialog.scrollTop=0
}
document.addEventListener('click',e=>{
 const b=e.target.closest('button');if(!b)return;const d=b.dataset;
 if(d.series){series=d.series;if(series!=='tokens'){span=7;metric=series;pinned=null;heatmap()}picked=null;trend();document.querySelector('[data-series="'+series+'"]').focus({preventScroll:true})}
 
 if(d.span){span=+d.span;picked=null;trend()}
 if(d.type){type=d.type;trend()}
 if(d.heat){heat=d.heat;heatmap()}
 if(d.metric&&data.hoursLocal){metric=d.metric;pinned=null;heatmap()}
 if(d.details)details(d.details);
 if(b.id==='close')$('info').close()
});
document.querySelector('.scroll').addEventListener('scroll',unTip);window.addEventListener('scroll',unTip);
new ResizeObserver(()=>{unTip();trend()}).observe($('chart'));
