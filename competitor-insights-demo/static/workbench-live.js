/* API adapter for the approved V2 interface; no prototype state is committed. */
let busy=false,lastError='';
const liveBaseRender=render;
render=function(){
 if(!task()){
  $('navigation').innerHTML=navItems.map(([id,icon,name])=>`<button data-view="${id}" class="${view===id?'active':''}"><span class="icon">${icon}</span>${name}</button>`).join('');
  $('task-select').innerHTML='';$('breadcrumb').textContent='研究任务';
  $('workspace').innerHTML=heading('研究任务','创建任务，开始一次有依据的竞品研究',`<button class="btn primary" data-action="new-task">＋ 新建研究</button>`)+`<section class="panel">${empty('尚无研究任务','填写研究问题、目标用户和核心任务后，Agent 才会发现相关竞品。','new-task','创建研究')}</section>`;
  return;
 }
 liveBaseRender();
 if(lastError)$('workspace').insertAdjacentHTML('afterbegin',`<div class="notice amber" role="alert">${escapeHtml(lastError)}</div>`);
 if(view==='sources'){
  const actions=$('workspace').querySelector('.page-head .actions');
  actions?.insertAdjacentHTML('afterbegin','<button class="btn" data-action="live-import">导入证据 CSV</button><input type="file" id="wb-csv" accept=".csv,text/csv" hidden>');
 }
};
researchGaps=t=>t.gaps||[];
planChoices=t=>t.planChoices||[];
matrixValue=function(t,p,index){
 const dim=(t.dimensions||[])[index];
 const es=verifiedEvidence(t).filter(e=>e.product===p.id);
 if(es.some(e=>e.direction==='contradict'))return {label:'资料有分歧',text:'存在相反材料，需核对原文和条件',source:'evidence',color:'amber'};
 const facts=es.filter(e=>dim&&e.facts?.[dim.key]);
 if(!facts.length)return {label:'待核实',text:es.length?'已收录原文，尚未提取该维度':'尚无确认资料',source:es.length?'evidence':'',color:'amber'};
 return {label:'原文支持的归纳',text:facts.map(e=>e.facts[dim.key].text).join('；'),source:'evidence',id:facts[0].id,color:'blue'};
};
function apiUrl(suffix=''){return '/api/workbench/tasks'+suffix;}
async function request(url,body){
 const options=body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)};
 const response=await fetch(url,options),data=await response.json();
 if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'请求字段无效，请核对填写内容');
 return data;
}
async function refresh(){const result=await request(apiUrl());state.tasks=result.tasks;state.active=state.tasks.some(t=>t.id===state.active)?state.active:state.tasks[0]?.id||null;render();}
async function perform(action,data={},label='正在保存…'){
 const t=task();if(!t)throw Error('请先创建研究任务');
 const saved=await request(apiUrl('/'+t.id+'/'+action),{revision:t.revision,data});
 state.tasks[state.tasks.findIndex(row=>row.id===saved.id)]=saved;state.active=saved.id;return saved;
}
async function run(fn,label='正在处理…'){
 if(busy)return;busy=true;
 const bar=document.createElement('div');bar.id='operation-status';bar.className='operation-status';bar.setAttribute('role','status');bar.textContent=label;$('workspace').prepend(bar);
 document.querySelectorAll('button,select,input').forEach(el=>el.disabled=true);
 try{await fn();lastError='';closeModal();render();notify('操作完成，数据已保存');}
 catch(error){lastError=error.message;notify(error.message);try{await refresh();}catch(_){} }
 finally{busy=false;bar.remove();$('reset').disabled=false;$('task-select').disabled=false;document.querySelectorAll('[data-action="close"]').forEach(el=>el.disabled=false);if(!$('overlay').hidden)$('modal').querySelectorAll('input,select,textarea,button').forEach(el=>el.disabled=false);render();}
}
function currentEvidence(t){return activeEvidence(t);}
const baseSourceDrawerLive=sourceDrawerV2;
sourceDrawerV2=function(e){baseSourceDrawerLive(e);const body=$('modal-content').querySelector('.modal-body');body.querySelector('.mini')?.remove();
 body.insertAdjacentHTML('beforeend',`<dl class="detail-list"><div><dt>取得时间</dt><dd>${escapeHtml(e.date||'未知')}</dd></div><div><dt>内容指纹</dt><dd>${escapeHtml(e.digest?.slice(0,16)||'人工资料')}</dd></div></dl><details style="margin:15px 0"><summary>完整原文</summary><pre style="white-space:pre-wrap;font:inherit;font-size:12px">${escapeHtml(e.body||e.excerpt)}</pre></details>`);
 if(/^https?:\/\//.test(e.source)){const a=document.createElement('a');a.href=e.source;a.target='_blank';a.rel='noopener';a.textContent='打开原始网页 ↗';body.append(a);}
};
function liveEvidence(id,snapshot){const e=snapshot?snapshot.evidence.find(e=>e.id===id):task().evidence.find(e=>e.id===id);if(!e)return notify('该版本没有对应资料');
 sourceDrawerV2(e);
 if(!snapshot&&e.status==='pending'){
  const body=$('modal-content').querySelector('.modal-body');body.insertAdjacentHTML('beforeend',`<label class="field" style="margin-top:15px">确认的连续原文（最多 3000 字）<textarea id="approve-excerpt">${escapeHtml(e.excerpt)}</textarea></label>`);
  body.insertAdjacentHTML('beforeend',`<button class="btn primary" data-action="approve-evidence" data-id="${e.id}">确认原文并入库</button>`);
 }
}
const baseManualFormLive=manualForm;
manualForm=function(id){baseManualFormLive(id);const body=$('modal-content').querySelector('.modal-body');body.insertAdjacentHTML('beforeend',`<label class="field">资料版本<input name="version" placeholder="未确认版本"></label><label class="field">证据方向<select name="direction"><option value="unknown">尚未判断</option><option value="support">支持</option><option value="contradict">相反材料</option></select></label><label class="field">关联已有判断（可选）<select name="judgmentTarget"><option value="">不指定</option>${(currentReport(task())?.judgments||[]).map(j=>`<option value="${j.id}">${j.id} · ${escapeHtml(j.title)}</option>`).join('')}</select></label>`);};
function newProduct(){openModal('添加候选竞品',`<form id="live-product"><div class="modal-body"><label class="field">产品名称<input required name="name" maxlength="100"></label><label class="field">公开来源 URL<input type="url" required name="url" placeholder="https://…"></label><label class="field">关系分类<select name="kind"><option>直接竞品</option><option>替代方案</option><option>参考产品</option></select></label><label class="field">纳入理由<textarea required name="fit"></textarea></label><label class="field">已知流程<input name="flow" placeholder="待核实"></label></div>${formFoot('添加候选')}</form>`);}
function editProduct(id){const p=task().pool.find(p=>p.id===id);newProduct();$('modal-title').textContent='修订候选与采集来源';const f=$('live-product');for(const k of ['name','url','kind','fit','flow'])f.elements[k].value=p[k]||'';f.querySelector('.modal-body').insertAdjacentHTML('beforeend',`<input type="hidden" name="id" value="${p.id}"><label class="field">产品定位<input name="summary" value="${escapeHtml(p.summary)}"></label><label class="field">待核实问题<textarea name="why">${escapeHtml(p.why)}</textarea></label><p class="mini">保存后需重新确认研究范围。已有报告和原文快照保留；后续采集采用此处填写的具体来源页。</p>`);f.querySelector('[type="submit"]').textContent='保存修订';}
function makeRetest(id){const e=task().events.find(e=>e.id===id);openModal('针对性复验',`<form id="live-retest"><div class="modal-body"><div class="quote">${escapeHtml(e.after)}</div><label class="field">测试版本<input name="version" required value="${escapeHtml(e.version_tested||'')}"></label><label class="field">测试条件<input name="conditions" required value="${escapeHtml(e.conditions||'')}"></label><label class="field">实际观察<textarea name="result" required>${escapeHtml(e.result||'')}</textarea></label><input type="hidden" name="id" value="${id}"></div>${formFoot('保存真实复验记录')}</form>`);}
document.addEventListener('click',event=>{
 const b=event.target.closest('button');if(!b||b.disabled||busy)return;
 const t=task(),a=b.dataset.action,id=b.dataset.id;
 if(b.dataset.view){go(b.dataset.view);return;}
 if(b.dataset.type){typeFilter=b.dataset.type;render();return;}
 if(b.dataset.taskFilter){taskFilter=b.dataset.taskFilter;render();return;}
 if(b.dataset.v2Tab){evidenceTab=b.dataset.v2Tab;render();return;}
 if(b.dataset.v2Walk){walkTab=b.dataset.v2Walk;render();return;}
 if(a==='close'){closeModal();return;}
 if(a==='new-task'){taskForm();return;}
 if(a==='brief'||a==='v2-brief'){boundaryFormV2();return;}
 if(a==='open-task'){state.active=id;go('scope');return;}
 if(a==='discover'){run(()=>perform('discover'), 'Agent 正在实际搜索、比较候选并设置研究维度…');return;}
 if(a==='add-product'){newProduct();return;}
 if(a==='live-edit-product'){editProduct(id);return;}
 if(a==='product-detail'){
  const p=t.pool.find(p=>p.id===id);openModal(p.name,`<div class="modal-body">${pill(p.kind,'blue')}<dl class="detail-list"><div><dt>纳入理由</dt><dd>${escapeHtml(p.fit)}</dd></div><div><dt>发现依据</dt><dd>${(p.sources||[p.url]).map(escapeHtml).join('<br>')}</dd></div><div><dt>流程信息</dt><dd>${escapeHtml(p.flow)}</dd></div><div><dt>待核实</dt><dd>${escapeHtml(p.why)}</dd></div></dl><button class="btn primary" data-action="live-edit-product" data-id="${p.id}">修订分类与采集来源</button></div>`,true);return;
 }
 if(a==='confirm-scope'){run(async()=>{await perform('confirm_scope');view='sources';});return;}
 if(a==='collect'){run(()=>perform('collect'),'正在读取公开来源、核对采集规则并保存快照…');return;}
 if(a==='live-import'){$('wb-csv').click();return;}
 if(a==='manual'){manualForm(id);return;}
 if(a==='evidence'||a==='v2-evidence-current'){liveEvidence(id);return;}
 if(a==='v2-evidence'){liveEvidence(id,t.reports.find(r=>r.version===Number(b.dataset.r)));return;}
 if(a==='approve-evidence'){run(()=>perform('approve',{id,excerpt:$('approve-excerpt')?.value||t.evidence.find(e=>e.id===id).excerpt}));return;}
 if(a==='live-extract'){run(()=>perform('extract'),'Agent 正在按研究维度打开原文并提取可引用信息…');return;}
 if(a==='v2-fact'){
  const p=t.pool.find(p=>p.id===id),dim=(t.dimensions||[])[Number(b.dataset.key)],es=verifiedEvidence(t).filter(e=>e.product===id);
  openModal('对比信息依据 · '+p.name,`<div class="modal-body"><h3>${escapeHtml(dim?.label||'待设置维度')}</h3>${es.map(e=>`<div class="quote">${escapeHtml(dim&&e.facts?.[dim.key]?.text||'尚无该维度的有效提取')}<p>${escapeHtml(dim&&e.facts?.[dim.key]?.quote||'')}</p><button class="ref" data-action="v2-evidence-current" data-id="${e.id}">${e.id}</button></div>`).join('')}<p class="mini">归纳附原文引用；归纳是否忠实仍需要核对，不能当作操作实测。</p></div>`,true);return;
 }
 if(a==='csv'||a==='v2-export-matrix'){location.href=apiUrl('/'+t.id+'/export/'+(a==='csv'?'evidence':'matrix'));return;}
 if(a==='v2-plan'||a==='plan-walks'){run(async()=>{await perform('plan');walkTab='plan';view='walks';});return;}
 if(a==='v2-confirm-plan'){run(async()=>{await perform('confirm_plan',{selected:t.planSelection});walkTab='board';});return;}
 if(a==='walk'){recordWalk(id);return;}
 if(a==='start-walk'){run(()=>perform('walk',{id,start:true}));return;}
 if(a==='report'){run(async()=>{await perform('report');view='reports';},'Agent 正在查阅本轮范围、原文和实际走查，核验引用并生成报告…');return;}
 if(a==='v2-review-report'||a==='review-report'){
  const r=t.reports.find(r=>r.version===Number(b.dataset.r))||currentReport(t);openModal('复核报告 V'+r.version,`<form id="v2-review"><div class="modal-body"><label class="field">复核意见<textarea required name="note">${escapeHtml(r.note)}</textarea></label><input type="hidden" name="version" value="${r.version}"></div>${formFoot('保存复核')}</form>`);return;
 }
 if(a==='v2-view-report'){t.viewReport=Number(b.dataset.r);closeModal();go('reports');return;}
 if(a==='v2-walk-snapshot'||a==='walk-snapshot'){
  const r=t.reports.find(r=>r.version===Number(b.dataset.r))||currentReport(t),w=r?.walks.find(w=>w.id===id);if(w)openModal('报告走查快照',`<div class="modal-body"><h3>${escapeHtml(w.name)} · ${escapeHtml(w.version)}</h3><div class="quote">${escapeHtml(w.result)}</div><p>${escapeHtml(w.conditions)}</p></div>`,true);return;
 }
 if(a==='v2-export-report'||a==='export-report'){location.href=apiUrl('/'+t.id+'/reports/'+currentReport(t).version+'/export');return;}
 if(a==='v2-watch-judgment'){
  const r=t.reports.find(r=>r.version===Number(b.dataset.r)),j=r.judgments.find(j=>j.id===id);openModal('建立判断监测',`<form id="v2-monitor"><div class="modal-body"><div class="quote">${escapeHtml(j.title)}</div><label class="field">产品<select name="product">${r.products.map(p=>`<option value="${p.id}">${escapeHtml(p.name)}</option>`).join('')}</select></label><label class="field">监测主题<input required name="title" value="${escapeHtml(j.title)}"></label><label class="field">频率<select name="frequency"><option>手动</option><option>每周</option><option>每两周</option></select></label><input type="hidden" name="judgmentId" value="${j.id}"><input type="hidden" name="version" value="${r.version}"><span class="mini">手动检查可立即使用；每周或每两周由本地服务定时检查，需保持服务运行。</span></div>${formFoot('建立监测')}</form>`);return;
 }
 if(a==='v2-check'||a==='check-updates'){run(()=>perform('check'),'正在核对来源正文与已保存的内容指纹…');return;}
 if(a==='toggle-monitor'){run(()=>perform('toggle_monitor',{id}));return;}
 if(a==='v2-new-source'){liveEvidence(t.events.find(e=>e.id===id).newEvidence);return;}
 if(a==='retest'){makeRetest(id);return;}
});
document.addEventListener('submit',event=>{
 const form=event.target;event.preventDefault();if(busy)return;const d=Object.fromEntries(new FormData(form));
 if(form.getAttribute('id')==='task-form'){
  const data={title:d.title,topic:d.topic||task()?.topic||'custom',question:d.question,users:d.users,job:d.job,goal:d.goal,budget:Number(d.budget),minutes:90};
  run(async()=>{if(d.edit==='yes'){await perform('brief',data);}else{const t=await request(apiUrl(),data);state.tasks.unshift(t);state.active=t.id;view='scope';}});return;
 }
 if(form.getAttribute('id')==='v2-boundary'){run(()=>perform('brief',{...d,minutes:Number(d.minutes),budget:Number(d.budget)}));return;}
 if(form.getAttribute('id')==='live-product'){run(()=>perform(d.id?'edit_product':'add_product',d));return;}
 if(form.getAttribute('id')==='manual-form'){run(()=>perform('manual',d));return;}
 if(form.getAttribute('id')==='walk-form'){run(()=>perform('walk',d));return;}
 if(form.getAttribute('id')==='v2-review'){run(()=>perform('review',{version:Number(d.version),note:d.note}));return;}
 if(form.getAttribute('id')==='v2-monitor'){run(async()=>{await perform('monitor',{...d,version:Number(d.version)});view='monitor';});return;}
 if(form.getAttribute('id')==='live-retest'){run(()=>perform('retest',d));return;}
});
document.addEventListener('change',event=>{
 if(busy)return;
 if(event.target.id==='wb-csv'){const file=event.target.files[0];if(file){if(file.size>2_000_000){notify('CSV 超过 2 MB');return;}run(async()=>{const csv=await file.text();await perform('import_csv',{csv});});}return;}
 if(event.target.id==='task-select'){state.active=event.target.value;query='';typeFilter='全部';render();return;}
 if(event.target.dataset.product){const t=task(),id=event.target.dataset.product,ids=selectedProducts(t).map(p=>p.id).filter(x=>x!==id);if(event.target.checked)ids.push(id);run(()=>perform('scope',{selected:ids}));return;}
 if(event.target.dataset.planP){const t=task(),id=event.target.dataset.planP;t.planSelection=event.target.checked?[...new Set([...t.planSelection,id])]:t.planSelection.filter(x=>x!==id);render();}
});
document.addEventListener('input',event=>{if(event.target.id==='search'){const position=event.target.selectionStart;query=event.target.value;render();$('search').focus();$('search').setSelectionRange(position,position);}});
document.addEventListener('keydown',event=>{if(event.key==='Escape'&&!busy)closeModal();});
$('overlay').onclick=event=>{if(event.target===$('overlay')&&!busy)closeModal();};
$('reset').textContent='刷新工作区';$('reset').onclick=()=>run(refresh);
state={tasks:[],active:null};
refresh().catch(error=>{$('workspace').innerHTML=heading('连接失败',escapeHtml(error.message),'<button class="btn primary" onclick="location.reload()">重新连接</button>');});
