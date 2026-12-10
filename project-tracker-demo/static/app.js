(() => {
    'use strict';
    const TODAY = new Date().toLocaleDateString('sv-SE'),
        $ = id => document.getElementById(id);
    let db;
    let view = ['home', 'projects', 'requirements', 'issues', 'delivery', 'changes', 'resources', 'reports', 'sync'].includes(location.hash.slice(1)) ? location.hash.slice(1) : 'home',
        scope = 'all',
        search = '',
        statusFilter = 'all',
        ownerFilter = 'all',
        current = null,
        toastTimer, previousFocus;
    const navs = [
        ['home', '工作台', '◫'],
        ['projects', '项目总览', '▦'],
        ['requirements', '需求管理', '☷'],
        ['issues', '风险与问题', '◇'],
        ['delivery', '里程碑与发布', '↗'],
        ['changes', '变更申请', '⇄'],
        ['resources', '人员安排', '♧'],
        ['reports', '项目报告', '▧'],
        ['sync', '数据同步', '⟳']
    ];
    const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({
            '&': '&amp;',
            '<': '&lt;',
            '>': '&gt;',
            '"': '&quot;',
            "'": '&#39;'
        } [c])),
        pr = id => db.projects.find(x => x.id === id),
        rq = id => db.requirements.find(x => x.id === id),
        day = d => d ? d.slice(0, 10) : '—',
        active = r => r.committed && r.status !== '已取消',
        accepted = r => r.status === '已验收',
        late = r => active(r) && !accepted(r) && r.forecast > r.ddl;
    const reqs = () => db.requirements.filter(r => scope === 'all' || r.p === scope),
        projectList = () => db.projects.filter(p => scope === 'all' || p.id === scope),
        issueList = () => db.issues.filter(i => scope === 'all' || rq(i.req).p === scope),
        changeList = () => db.changes.filter(c => scope === 'all' || rq(c.req).p === scope),
        blocked = r => db.issues.some(i => i.req === r.id && i.type === '问题' && i.status !== '已关闭') || r.deps.some(id => !accepted(rq(id)));
    const tag = (s, c = '') => `<span class="badge ${c}"><span class="dot"></span>${esc(s)}</span>`,
        state = r => tag(r.status, accepted(r) ? 'green' : r.status === '待验收' ? 'blue' : ''),
        pct = r => r.tasks.length ? Math.round(r.tasks.filter(t => t.done).length / r.tasks.length * 100) : 0;
    async function api(path, options = {}) {
        const r = await fetch(path, {
            ...options,
            headers: {
                'Content-Type': 'application/json',
                ...options.headers
            }
        });
        const body = await r.json();
        if (!r.ok) {
            const text = typeof body.detail === 'string' ? body.detail : '请核对输入字段后重试';
            throw Error(text)
        }
        return body
    }
    async function refresh() {
        db = await api('/api/workspace');
        render()
    }
    async function act(action, id, data = {}) {
        try {
            await api('/api/workspace/actions', {
                method: 'POST',
                body: JSON.stringify({
                    action,
                    id,
                    data,
                    revision: db.revision
                })
            });
            await refresh()
        } catch (e) {
            await refresh();
            throw e
        }
    }

    function toast(s) {
        $('toast').textContent = s;
        $('toast').hidden = false;
        clearTimeout(toastTimer);
        toastTimer = setTimeout(() => $('toast').hidden = true, 3500)
    }

    function selectScope() {
        return `<select id="scope" class="scope" aria-label="项目范围"><option value="all">全部项目</option>${db.projects.map(p=>`<option value="${p.id}" ${scope===p.id?'selected':''}>${esc(p.name)}</option>`).join('')}</select>`
    }

    function heading(title, subtitle, buttons = '') {
        return `<div class="heading"><div><h1>${title}</h1><p>${subtitle}</p></div><div class="actions">${selectScope()}${buttons}</div></div>`
    }

    function footer() {
        return `<footer class="footer"><span>项目交付台账 · 虚构样例 · 本地数据库已保存</span><span>飞书：${db.sync.error?'需要处理':db.sync.lastSuccess?'已连接':'等待连接'} · <button class="text" data-go="sync">查看同步状态</button></span></footer>`
    }

    function go(v) {
        view = v;
        location.hash = v;
        search = '';
        statusFilter = 'all';
        ownerFilter = 'all';
        render();
        window.scrollTo({
            top: 0
        })
    }

    function rowsProjects() {
        return projectList().map(p => {
            const rs = db.requirements.filter(r => r.p === p.id && active(r)),
                done = rs.filter(accepted).length,
                risks = rs.filter(r => late(r) || blocked(r)).length;
            return `<tr><td><button class="text projectname" data-project="${p.id}">${esc(p.name)}</button><span class="muted">${p.id}</span></td><td>${esc(p.owner)}</td><td>${done} / ${rs.length} 已验收 <span class="muted small">人工进度 ${p.progress}%</span><div class="bar"><i style="width:${rs.length?done/rs.length*100:0}%"></i></div></td><td>${risks?tag(risks+' 项需跟进','amber'):tag(rs.length?'正常':'待确认需求范围',rs.length?'green':'amber')}</td><td>${day(p.ddl)}</td><td>${esc(p.version)}</td><td><button class="text" data-project="${p.id}">查看需求 →</button><br><button class="text small" data-projectedit="${p.id}">更新项目进展</button></td></tr>`
        }).join('')
    }

    function projectTable() {
        return `<div class="tablewrap"><table><thead><tr><th>项目名称</th><th>负责团队</th><th>本期需求进展</th><th>交付状态</th><th>交付 DDL</th><th>正式版本</th><th></th></tr></thead><tbody>${rowsProjects()}</tbody></table></div>`
    }

    function followups() {
        const items = issueList().filter(i => i.status !== '已关闭');
        return items.map(i => `<div class="item"><span class="symbol">!</span><div class="body"><h3><button class="text" data-issue="${i.id}">${esc(i.name)}</button></h3><p>${esc(rq(i.req).name)} · ${esc(i.owner)} · ${day(i.due)} 前处理</p></div>${tag(i.due<TODAY?'已逾期':'待跟进',i.due<TODAY?'red':'amber')}</div>`).join('') || '<div class="empty">当前没有待跟进问题</div>'
    }

    function home() {
        const rs = reqs().filter(active),
            done = rs.filter(accepted).length;
        return heading('工作台', '查看项目进展与今天需要跟进的事项', `<button class="primary" data-do="new-issue">＋ 登记问题</button>`) + `<div class="stats"><button class="stat" data-go="projects"><span class="mark">▦</span><label>在跟项目</label><strong>${projectList().length}</strong><small>当前工作范围</small></button><button class="stat" data-go="requirements"><span class="mark">✓</span><label>本期需求验收</label><strong>${done}<span style="font-size:16px;color:#9cacb4"> / ${rs.length}</span></strong><small>按本期承诺范围统计</small></button><button class="stat" data-filter="late"><span class="mark">↗</span><label>预计延期需求</label><strong class="redtext">${rs.filter(late).length}</strong><small>预计完成晚于硬性 DDL</small></button><button class="stat" data-go="issues"><span class="mark">◇</span><label>待跟进风险与问题</label><strong>${issueList().filter(i=>i.status!=='已关闭').length}</strong><small>未关闭的协作事项</small></button></div><section class="panel"><div class="panelhead"><h2>项目进展</h2><button class="text small" data-go="projects">全部项目 →</button></div>${projectTable()}</section><div class="twocol"><section class="panel"><div class="panelhead"><h2>待跟进事项</h2><button class="text small" data-go="issues">查看全部 →</button></div><div class="panelbody">${followups()}</div></section><section class="panel"><div class="panelhead"><h2>最近动态</h2><button class="text small" data-do="report">生成状态报告</button></div><div class="panelbody timeline">${db.logs.slice(0,4).map(l=>`<div><time>${esc(l.at)}</time><p>${esc(l.text)}</p></div>`).join('')}</div></section></div>`
    }

    function projects() {
        return heading('项目总览', '集中查看交付进展、近期节点与关联需求') + `<section class="panel"><div class="panelhead"><h2>项目列表 <span class="muted small">${projectList().length} 个项目</span></h2><button class="text small" data-do="report">导出状态报告</button></div>${projectTable()}</section><section class="panel"><div class="panelhead"><h2>近期里程碑</h2></div><div class="panelbody">${milestones()}</div></section>`
    }

    function requirementRows() {
        return reqs().filter(r => (statusFilter === 'all' || statusFilter === 'late' && late(r) || statusFilter === 'blocked' && blocked(r) || statusFilter === 'backlog' && !r.committed || r.status === statusFilter) && (ownerFilter === 'all' || r.owner === ownerFilter) && (r.name + r.id + r.owner).includes(search)).map(r => `<tr><td><button class="text projectname" data-req="${r.id}">${esc(r.name)}</button><span class="muted">${r.id} · ${esc(pr(r.p).name)}${!r.committed?' · 后续需求池':''}</span></td><td>${esc(r.owner)}</td><td>${tag(r.priority)}</td><td>${state(r)}${blocked(r)?' '+tag('阻塞','amber'):''}</td><td>${r.tasks.filter(t=>t.done).length} / ${r.tasks.length} 项<div class="bar"><i style="width:${pct(r)}%"></i></div></td><td>${day(r.plan)}</td><td class="${late(r)?'redtext':''}">${day(r.forecast)}</td><td>${day(r.ddl)}</td><td><button class="text" data-req="${r.id}">详情</button></td></tr>`).join('') || '<tr><td colspan="9" class="empty">没有符合条件的需求</td></tr>'
    }

    function requirements() {
        return heading('需求管理', '跟进负责人、任务进展与交付日期', `<button class="primary" data-do="new-req">＋ 新建需求</button>`) + `<section class="panel"><div class="filters"><input id="req-search" placeholder="搜索需求、编号或负责人" aria-label="搜索需求" value="${esc(search)}"><select id="req-status" aria-label="需求状态">${[['all','全部状态'],['进行中','进行中'],['待验收','待验收'],['已验收','已验收'],['late','预计延期'],['blocked','存在阻塞'],['backlog','后续需求池']].map(([v,t])=>`<option value="${v}" ${v===statusFilter?'selected':''}>${t}</option>`).join('')}</select><select id="req-owner" aria-label="需求负责人"><option value="all">全部负责人</option>${[...new Set(reqs().map(r=>r.owner))].map(n=>`<option ${n===ownerFilter?'selected':''}>${esc(n)}</option>`).join('')}</select><span class="small muted" style="margin-left:auto">${reqs().length} 项需求</span></div><div class="tablewrap"><table style="min-width:1030px"><thead><tr><th>需求名称</th><th>负责人</th><th>优先级</th><th>状态</th><th>任务进展</th><th>原计划</th><th>最新预计</th><th>硬性 DDL</th><th></th></tr></thead><tbody id="req-rows">${requirementRows()}</tbody></table></div></section>`
    }

    function issues() {
        return heading('风险与问题', '记录阻塞与交付风险，持续跟进责任人和处理结果', `<button class="primary" data-do="new-issue">＋ 登记风险 / 问题</button>`) + `<section class="panel"><div class="panelhead"><h2>跟进清单</h2><span class="small muted">${issueList().filter(i=>i.status!=='已关闭').length} 项未关闭</span></div><div class="tablewrap"><table><thead><tr><th>事项 / 关联需求</th><th>类型</th><th>影响</th><th>处理人</th><th>要求解决</th><th>状态</th><th></th></tr></thead><tbody>${issueList().map(i=>`<tr><td><button class="text projectname" data-issue="${i.id}">${esc(i.name)}</button><span class="muted">${i.id} · ${esc(rq(i.req).name)}</span></td><td>${tag(i.type,i.type==='问题'?'red':'amber')}</td><td>${i.severity}</td><td>${esc(i.owner)}</td><td class="${i.due<TODAY&&i.status!=='已关闭'?'redtext':''}">${day(i.due)}</td><td>${tag(i.status,i.status==='已关闭'?'green':'amber')}</td><td><button class="text" data-issue="${i.id}">跟进</button></td></tr>`).join('')}</tbody></table></div></section>`
    }

    function milestones() {
        return db.milestones.filter(m => scope === 'all' || m.p === scope).map(m => {
            const done = m.reqs.filter(id => accepted(rq(id))).length;
            return `<div class="milestone"><div class="actions" style="justify-content:space-between"><div><b>${m.name}</b><p class="small muted">${esc(pr(m.p).name)} · ${m.date}</p></div>${tag(m.confirmed?'已确认':done===m.reqs.length?'待负责人确认':'进行中',m.confirmed?'green':done===m.reqs.length?'blue':'')}</div><p class="small muted" style="margin-top:10px">关联需求验收 ${done} / ${m.reqs.length}</p><div class="bar"><i style="width:${m.reqs.length?done/m.reqs.length*100:0}%"></i></div><div class="actions" style="margin-top:10px">${m.reqs.map(id=>`<button class="text small" data-req="${id}">${esc(rq(id).name)} ${accepted(rq(id))?'✓':''}</button>`).join('　')}</div></div>`
        }).join('') || '<p class="muted small">暂无关联里程碑</p>'
    }

    function delivery() {
        return heading('里程碑与发布', '核对交付节点、发布结果与实际包含的需求', `<button class="primary" data-do="new-milestone">＋ 新建里程碑</button>`) + `<div class="twocol"><section class="panel"><div class="panelhead"><h2>交付里程碑</h2></div><div class="panelbody">${milestones()}</div></section><section class="panel"><div class="panelhead"><h2>正式版本</h2>${tag('production','blue')}</div><div class="panelbody">${projectList().map(p=>`<div class="item"><div class="body"><h3>${esc(p.name)}</h3><p>最近成功发布 · ${p.lastResult==='failed'?'最近一次发布失败':''}</p></div><b>${esc(p.version)}</b></div>`).join('')}</div></section></div><section class="panel"><div class="panelhead"><h2>发布记录</h2><span class="muted small">来源：发布回执</span></div><div class="tablewrap"><table><thead><tr><th>项目</th><th>版本 / 环境</th><th>发布结果</th><th>包含需求</th><th>发布日期</th><th></th></tr></thead><tbody>${db.releases.filter(r=>scope==='all'||r.p===scope).slice().reverse().map(r=>`<tr><td>${esc(pr(r.p).name)}</td><td>${esc(r.version)}<span class="muted">${esc(r.environment)}</span></td><td>${tag(r.result,r.result==='成功'?'green':'red')}</td><td>${r.reqs.map(id=>`<button class="text" data-req="${id}">${esc(rq(id).name)}</button>`).join('、')}</td><td>${esc(r.date)}</td><td><button class="text" data-release="${db.releases.indexOf(r)}">回执详情</button></td></tr>`).join('')||'<tr><td colspan="6" class="empty">暂无发布记录</td></tr>'}</tbody></table></div></section>`
    }

    function changes() {
        return heading('变更申请', '跟进交付日期与范围调整的确认结果', `<button class="primary" data-do="new-change">＋ 提交变更申请</button>`) + `<section class="panel"><div class="panelhead"><h2>申请列表</h2><span class="small muted">${changeList().filter(c=>c.status==='待确认').length} 项待项目经理确认</span></div><div class="tablewrap"><table><thead><tr><th>申请编号 / 需求</th><th>变更内容</th><th>申请人</th><th>状态</th><th>确认人</th><th></th></tr></thead><tbody>${changeList().map(c=>`<tr><td>${c.id}<span class="muted">${esc(rq(c.req).name)}</span></td><td>${c.field==='ddl'?'硬性 DDL → '+c.value:'加入本期交付范围'}</td><td>${esc(c.by)}</td><td>${tag(c.status,c.status==='待确认'?'amber':c.status==='已批准'?'green':'')}</td><td>${c.approver||'周经理'}</td><td><button class="text" data-change="${c.id}">申请详情</button></td></tr>`).join('')||'<tr><td colspan="6" class="empty">暂无变更申请</td></tr>'}</tbody></table></div></section>`
    }

    function sync() {
        const info = db.sync;
        return heading('数据同步', '飞书协作表与本地数据库同步，发布数据由流水线回执维护', `<button class="primary" data-do="sync-now" ${info.running?'disabled':''}>${info.running?'同步中…':'立即同步'}</button>`) + `<section class="panel"><div class="panelhead"><h2>飞书多维表格</h2>${tag(info.error?'需要处理':info.lastSuccess?'已连接':'待连接',info.error?'amber':info.lastSuccess?'green':'')}</div><div class="panelbody"><div class="mini"><div><span class="muted small">最近成功同步</span><b style="font-size:13px">${esc(info.lastSuccess||'—')}</b></div><div><span class="muted small">待同步记录</span><b>${info.pending.length}</b></div><div><span class="muted small">同步方式</span><b style="font-size:13px">后台定时 / 操作后同步</b></div></div>${info.error?`<div class="notice" role="alert">${esc(info.error)}</div>`:''}${info.legacyPending?.length?`<div class="notice">原单表还有 ${info.legacyPending.length} 项发布摘要待回写。<button class="text" data-do="retry-legacy">重试原单表</button></div>`:''}<div class="actions">${info.url?`<a class="buttonlink" href="${esc(info.url)}" target="_blank" rel="noopener">打开飞书协作表 ↗</a>`:''}<button data-do="connection-detail">查看连接与同步规则</button></div></div></section><section class="panel"><div class="panelhead"><h2>待同步记录</h2><span class="small muted">已保存到本地数据库，失败后可重试；冲突不会静默覆盖</span></div><div class="panelbody">${info.pending.map(l=>`<div class="item"><div class="body"><h3>${esc(l.id)} · ${esc(l.kind)}</h3><p>${esc(l.error||'等待后台同步')}</p></div>${tag(l.error?'需处理':'待同步',l.error?'amber':'')}${l.error?`<button class="small" data-resolve="${l.id}" data-kind="${l.kind}">核对冲突</button>`:''}</div>`).join('')||'<div class="empty">暂无待同步记录</div>'}</div></section>`
    }

    function resources() {
        const tasks = reqs().flatMap(r => r.tasks.filter(t => !t.done).map(t => ({
                ...t,
                req: r
            }))),
            names = [...new Set(tasks.map(t => t.owner))];
        return heading('人员安排', '查看未完成任务与交付日期，定位需要协调的人员安排') + `<section class="panel"><div class="panelhead"><h2>任务安排</h2><button class="text small" data-do="new-issue">登记协调事项</button></div><div class="tablewrap"><table><thead><tr><th>执行人</th><th>未完成任务</th><th>关联需求</th><th>计划完成</th><th>安排状态</th></tr></thead><tbody>${names.flatMap(name=>{const ts=tasks.filter(t=>t.owner===name);return ts.map(t=>`<tr><td>${esc(name)}</td><td>${esc(t.name)}</td><td><button class="text" data-req="${t.req.id}">${esc(t.req.name)}</button><span class="muted">${esc(pr(t.req.p).name)}</span></td><td>${esc(t.date)}</td><td>${ts.filter(x=>x.date===t.date).length>1?tag('同日交付集中','amber'):tag('待执行')}</td></tr>`)}).join('')||'<tr><td colspan="5" class="empty">暂无未完成任务</td></tr>'}</tbody></table></div></section>`
    }

    function reports() {
        return heading('项目报告', '整理当前进展、交付偏差和待协调事项', `<button class="primary" data-do="report">导出报告</button>`) + `<div class="twocol"><section class="panel"><div class="panelhead"><h2>当前状态报告</h2>${tag('待核对','amber')}</div><div class="panelbody weektext">${esc(reportText())}</div></section><section class="panel"><div class="panelhead"><h2>项目动态</h2></div><div class="panelbody timeline">${db.logs.slice(0,10).map(l=>`<div><time>${esc(l.at)}</time><p>${esc(l.text)}</p></div>`).join('')}</div></section></div>`
    }

    function render() {
        $('nav').innerHTML = navs.map(([v, t, icon]) => `<button data-go="${v}" class="${v===view?'active':''}" ${v===view?'aria-current="page"':''}><span class="navicon">${icon}</span>${t}</button>`).join('');
        $('crumb').textContent = navs.find(x => x[0] === view)[1];
        $('content').innerHTML = ({
            home,
            projects,
            requirements,
            issues,
            delivery,
            changes,
            resources,
            reports,
            sync
        } [view])() + footer()
    }

    function modal(title, html, onSubmit, label = '保存') {
        $('modal-content').innerHTML = `<form id="dialog-form"><div class="dialogtitle"><h2>${title}</h2><button type="button" data-do="close-modal">关闭 ×</button></div>${html}<p id="form-error" class="redtext small" role="alert"></p><div class="actions" style="justify-content:flex-end;margin-top:22px"><button type="button" data-do="close-modal">取消</button><button type="submit" class="primary">${label}</button></div></form>`;
        $('dialog-form').onsubmit = async e => {
            e.preventDefault();
            const button = e.submitter;
            button.disabled = true;
            try {
                await onSubmit(new FormData(e.target));
                $('modal').close();
                render();
                if (current) drawReq(current)
            } catch (err) {
                $('form-error').textContent = err.message
            } finally {
                button.disabled = false
            }
        };
        $('modal').showModal()
    }

    function openDrawer(title, id, html, badges = '') {
        previousFocus = document.activeElement;
        $('drawer-id').textContent = id;
        $('drawer-title').textContent = title;
        $('drawer-badges').innerHTML = badges;
        $('drawer-body').innerHTML = html;
        $('drawer').hidden = false;
        $('drawer-close').focus()
    }

    function closeDrawer() {
        $('drawer').hidden = true;
        current = null;
        if (previousFocus?.isConnected) previousFocus.focus()
    }

    function drawReq(id) {
        const r = rq(id);
        current = id;
        const deployment = db.releases.filter(x => x.reqs.includes(id));
        openDrawer(r.name, r.id + '　/　' + pr(r.p).name, `<div class="meta"><div><span>需求负责人</span><p>${esc(r.owner)}</p></div><div><span>验收人</span><p>${esc(r.reviewer)}</p></div><div><span>原计划完成</span><p>${esc(r.plan)}</p></div><div><span>最新预计完成</span><p class="${late(r)?'redtext':''}">${esc(r.forecast)}</p></div><div><span>硬性 DDL</span><p>${esc(r.ddl)}</p></div><div><span>交付范围</span><p>${r.committed?'本期承诺':'后续需求池'}</p></div></div><div class="actions"><button class="primary" data-progress="${r.id}" ${accepted(r)||r.acceptanceRequested?'disabled':''}>更新进展</button><button data-newchange="${r.id}">申请变更</button><button data-followreq="${r.id}">登记跟进</button></div><div class="section"><h3>验收标准</h3><p class="small" style="color:#708692">${esc(r.standard)}</p></div><div class="section"><div class="actions" style="justify-content:space-between"><h3>执行任务</h3><button class="text small" data-addtask="${r.id}" ${accepted(r)||r.acceptanceRequested?'disabled':''}>＋ 拆分任务</button><span class="muted small">${r.tasks.filter(t=>t.done).length} / ${r.tasks.length} 已完成</span></div>${r.tasks.map(t=>`<div class="checkrow"><span style="color:${t.done?'#438c76':'#afbec5'}">${t.done?'✓':'○'}</span><div class="body"><b>${esc(t.name)}</b><small>${esc(t.owner)} · 计划 ${esc(t.date)}</small></div>${tag(t.done?'已完成':'未完成',t.done?'green':'')}</div>`).join('')||'<div class="notice">尚未拆分执行任务</div>'}</div><div class="section"><h3>关联依赖与问题</h3><button class="text small" data-deps="${r.id}" ${accepted(r)||r.acceptanceRequested?'disabled':''}>编辑前置需求</button>${r.deps.map(i=>`<p class="small"><button class="text" data-req="${i}">${esc(rq(i).name)}</button>　${state(rq(i))}</p>`).join('')}${db.issues.filter(i=>i.req===r.id&&i.status!=='已关闭').map(i=>`<div class="notice"><button class="text" data-issue="${i.id}">${esc(i.name)}</button><p>${esc(i.owner)} · ${day(i.due)} 前处理</p></div>`).join('')||(!r.deps.length?'<p class="small muted">暂无未解除依赖或问题</p>':'')}</div><div class="section"><h3>业务验收</h3><p>${state(r)}</p><p class="small muted">${accepted(r)?'已由指定验收人确认':r.acceptanceRequested?'已提交，等待 '+esc(r.reviewer)+' 确认':'验收结果由指定验收人确认'}</p><button style="margin-top:12px" data-acceptrequest="${r.id}" ${!r.committed||!r.tasks.length||accepted(r)||r.acceptanceRequested||r.tasks.some(t=>!t.done)||blocked(r)?'disabled':''}>提交验收</button></div><div class="section"><h3>发布记录</h3>${deployment.map(d=>`<div class="item"><div class="body"><h3>${esc(d.version)}</h3><p>${esc(d.date)} · ${esc(d.environment)}</p></div>${tag(d.result,d.result==='成功'?'green':'red')}</div>`).join('')||'<p class="small muted">暂无关联发布</p>'}</div><div class="section"><h3>跟进记录</h3>${(r.notes||[]).map(n=>`<div class="item"><div class="body"><h3>${esc(n.text)}</h3><p>何倩 · ${esc(n.at)}</p></div></div>`).join('')||'<p class="small muted">暂无跟进记录</p>'}</div>`, state(r) + ' ' + tag(r.priority) + (blocked(r) ? ' ' + tag('存在阻塞', 'amber') : ''));
    }

    function progressForm(id) {
        const r = rq(id);
        modal('更新需求进展', `<div class="formgrid"><label>需求负责人<input name="owner" required maxlength="160" value="${esc(r.owner)}"></label><label>最新预计完成<input type="date" name="forecast" required value="${esc(r.forecast)}"></label><label>当前状态<select name="status">${['待评审','待开始','进行中','待验收'].map(s=>`<option ${r.status===s?'selected':''}>${s}</option>`).join('')}</select></label><label>硬性 DDL<input readonly value="${esc(r.ddl)}"></label></div><h3>任务完成情况</h3>${r.tasks.map(t=>`<label class="checkrow"><input type="checkbox" name="task" value="${t.id}" ${t.done?'checked':''}><span class="body small">${esc(t.name)} · ${esc(t.owner)}</span></label>`).join('')}<div class="formgrid"><label class="full">进展说明<textarea name="note" rows="3" maxlength="160" required></textarea></label></div>`, async f => {
            await act('progress', id, {
                owner: f.get('owner'),
                forecast: f.get('forecast'),
                status: f.get('status'),
                done: f.getAll('task'),
                note: f.get('note')
            });
            toast('进展已保存，等待同步')
        }, '保存更新')
    }

    function requirementOptions(id) {
        return (id ? [rq(id)] : reqs()).map(r => `<option value="${r.id}">${r.id} ${esc(r.name)}</option>`).join('')
    }

    function changeForm(id) {
        modal('提交变更申请', `<div class="formgrid"><label class="full">关联需求<select name="req">${requirementOptions(id)}</select></label><label>变更类型<select name="field"><option value="ddl">调整硬性 DDL</option><option value="scope">加入本期范围</option></select></label><label>建议交付 DDL<input type="date" name="date" required></label><label class="full">申请原因与影响<textarea name="reason" required rows="4" placeholder="说明调整原因、受影响交付及建议"></textarea></label><label>确认人<input value="周经理" readonly></label><label>申请人<input value="何倩" readonly></label></div>`, async f => {
            await act('new-change', '', {
                req: f.get('req'),
                field: f.get('field'),
                value: f.get('date'),
                reason: f.get('reason')
            });
            toast('申请已提交，原承诺保持不变')
        }, '提交申请')
    }

    function newReq() {
        modal('新建需求', `<div class="formgrid"><label class="full">所属项目<select name="project">${projectList().map(p=>`<option value="${p.id}">${esc(p.name)}</option>`).join('')}</select></label><label class="full">需求名称<input name="name" required placeholder="输入清晰的需求名称"></label><label>需求负责人<input name="owner" required></label><label>优先级<select name="priority"><option>P1</option><option>P0</option><option>P2</option></select></label><label>预计完成日期<input type="date" name="forecast" required></label><label>建议 DDL<input type="date" name="ddl" required></label><label class="full">验收标准<textarea name="standard" required rows="3"></textarea></label></div>`, async f => {
            await act('new-requirement', '', {
                p: f.get('project'),
                name: f.get('name'),
                owner: f.get('owner'),
                priority: f.get('priority'),
                forecast: f.get('forecast'),
                ddl: f.get('ddl'),
                standard: f.get('standard')
            });
            toast('需求已进入待评审需求池')
        }, '创建需求')
    }

    function issueForm() {
        modal('登记风险或问题', `<div class="formgrid"><label class="full">关联需求<select name="req">${requirementOptions()}</select></label><label>类型<select name="type"><option>问题</option><option>风险</option></select></label><label>影响程度<select name="severity"><option>高</option><option>中</option><option>低</option></select></label><label class="full">事项名称<input name="name" required></label><label>处理负责人<input name="owner" required></label><label>要求解决日期<input name="date" type="date" required></label><label class="full">交付影响<input name="impact" required></label><label class="full">下一行动<input name="action" required></label></div>`, async f => {
            await act('new-issue', '', {
                req: f.get('req'),
                type: f.get('type'),
                severity: f.get('severity'),
                name: f.get('name'),
                owner: f.get('owner'),
                due: f.get('date'),
                impact: f.get('impact'),
                action: f.get('action')
            });
            toast('事项已登记')
        }, '保存事项')
    }

    function issueDetail(id) {
        current = null;
        const i = db.issues.find(x => x.id === id);
        openDrawer(i.name, i.id + '　/　' + pr(rq(i.req).p).name, `<div class="meta"><div><span>关联需求</span><button class="text" data-req="${i.req}">${esc(rq(i.req).name)}</button></div><div><span>处理负责人</span><p>${esc(i.owner)}</p></div><div><span>要求解决时间</span><p>${esc(i.due)}</p></div><div><span>影响程度</span><p>${i.severity}</p></div></div><div class="section"><h3>交付影响</h3><p class="small">${esc(i.impact)}</p></div><div class="section"><h3>下一行动</h3><div class="checkrow"><div class="body"><b>${esc(i.action)}</b><small>${esc(i.owner)}</small></div>${tag(i.actionDone?'已完成':'未完成',i.actionDone?'green':'')}</div><div class="actions" style="margin-top:16px"><button class="primary" data-issuefollow="${i.id}">新增跟进记录</button><button data-requestclose="${i.id}" ${i.status==='已关闭'||i.closeRequested||!i.actionDone?'disabled':''}>${i.closeRequested?'已申请关闭':'申请关闭'}</button></div></div><div class="section"><h3>处理记录</h3>${(i.notes||[]).map(n=>`<div class="item"><div class="body"><h3>${esc(n.text)}</h3><p>${esc(n.at)} · 何倩</p></div></div>`).join('')||'<p class="small muted">暂无跟进记录</p>'}</div>`, tag(i.type, i.type === '问题' ? 'red' : 'amber') + ' ' + tag(i.status, 'amber'))
    }

    function followForm(id, isIssue = false) {
        modal('新增跟进记录', `<div class="formgrid"><label class="full">跟进内容<textarea name="note" required rows="4" placeholder="沟通结论、当前阻塞及下一行动"></textarea></label>${isIssue?'<label class="full"><span><input name="done" type="checkbox" style="display:inline;width:auto"> 本次行动已完成</span></label>':''}</div>`, async f => {
            await act(isIssue ? 'issue-follow' : 'follow', id, {
                note: f.get('note'),
                done: !!f.get('done')
            });
            toast('跟进记录已保存');
            if (isIssue) setTimeout(() => issueDetail(id), 0)
        }, '保存记录')
    }

    function reportText() {
        return `项目状态报告｜${TODAY}\n范围：${scope==='all'?'全部项目':pr(scope).name}\n\n交付进展\n${projectList().map(p=>{const rs=db.requirements.filter(r=>r.p===p.id&&active(r));return p.name+'：'+rs.filter(accepted).length+'/'+rs.length+' 项需求已验收；DDL '+p.ddl}).join('\n')}\n\n需要跟进\n${issueList().filter(i=>i.status!=='已关闭').map(i=>i.name+'｜'+i.owner+'｜'+i.due+'\n下一行动：'+i.action).join('\n')}\n\n待确认变更：${changeList().filter(c=>c.status==='待确认').length} 项\n\n本报告基于本地数据库当前快照生成。样例为虚构项目；验收、变更和里程碑确认以负责人记录为准。`
    }

    function reportModal() {
        modal('项目状态报告', `<div class="weektext" style="margin-top:20px">${esc(reportText())}</div>`, () => {
            const a = document.createElement('a'),
                u = URL.createObjectURL(new Blob([reportText()], {
                    type: 'text/plain;charset=utf-8'
                }));
            a.href = u;
            a.download = '项目状态报告.txt';
            a.click();
            setTimeout(() => URL.revokeObjectURL(u), 1000)
        }, '下载报告')
    }
    document.addEventListener('click', async e => {
        try {
            const b = e.target.closest('button');
            if (!b || b.disabled) return;
            if (b.dataset.resolve) {
                const kind = b.dataset.kind,
                    id = b.dataset.resolve;
                modal('核对冲突并保留本地版本', `<div class="notice">请先打开飞书协作表，对比 ${esc(id)} 的两端内容。继续后将以本地记录同步覆盖这一条飞书业务记录，操作前的飞书内容会保留在审计记录。也可以取消，在飞书恢复上次同步值后重试。</div>`, async () => {
                    await api('/api/workspace/conflicts/' + kind + '/' + id + '/keep-local', {
                        method: 'POST',
                        body: JSON.stringify({
                            revision: db.revision
                        })
                    });
                    await refresh();
                    toast('已保留本地版本，等待重试')
                }, '已核对，保留本地');
                return
            }
            if (b.dataset.projectedit) {
                const p = pr(b.dataset.projectedit);
                modal('更新项目进展', `<div class="formgrid"><label>人工进度（%）<input name="progress" type="number" min="0" max="100" required value="${p.progress}"></label><label>阶段<select name="stage">${['规划中','开发中','待验收','已交付'].map(x=>`<option ${x===p.stage?'selected':''}>${x}</option>`).join('')}</select></label><label class="full">下一步<input name="next_step" required value="${esc(p.next_step)}"></label></div>`, async f => {
                    const body = Object.fromEntries(['name', 'owner', 'stage', 'progress', 'milestone', 'due', 'risk', 'next_step'].map(k => [k, p[k]]));
                    body.progress = Number(f.get('progress'));
                    body.stage = f.get('stage');
                    body.next_step = f.get('next_step');
                    await api('/api/projects/' + p.id, {
                        method: 'PATCH',
                        body: JSON.stringify({
                            ...body,
                            revision: db.revision
                        })
                    });
                    await refresh();
                    toast('项目进展已保存')
                });
                return
            }
            if (b.dataset.addtask) {
                const id = b.dataset.addtask;
                modal('拆分执行任务', '<div class="formgrid"><label class="full">任务名称<input name="name" required></label><label>执行人<input name="owner" required></label><label>计划完成<input name="date" type="date" required></label></div>', f => act('new-task', id, Object.fromEntries(f)), '保存任务');
                return
            }
            if (b.dataset.deps) {
                const r = rq(b.dataset.deps);
                modal('编辑前置需求', db.requirements.filter(x => x.p === r.p && x.id !== r.id).map(x => `<label class="checkrow"><input type="checkbox" name="deps" value="${x.id}" ${r.deps.includes(x.id)?'checked':''}>${esc(x.name)}</label>`).join(''), f => act('dependencies', r.id, {
                    deps: f.getAll('deps')
                }));
                return
            }
            if (b.dataset.do === 'new-milestone') {
                modal('新建里程碑', `<div class="formgrid"><label>项目<select name="p">${projectList().map(p=>`<option value="${p.id}">${esc(p.name)}</option>`).join('')}</select></label><label>节点名称<input name="name" required></label><label>计划日期<input name="date" type="date" required></label><label class="full">关联需求编号<input name="reqs" required placeholder="例如 R-101,R-103（同一项目）"></label></div>`, f => act('new-milestone', '', {
                    p: f.get('p'),
                    name: f.get('name'),
                    date: f.get('date'),
                    reqs: f.get('reqs').split(/[,，\s]+/).filter(Boolean)
                }));
                return
            }
            if (b.dataset.go) {
                go(b.dataset.go);
                return
            }
            if (b.dataset.project) {
                scope = b.dataset.project;
                go('requirements');
                return
            }
            if (b.dataset.filter) {
                go('requirements');
                statusFilter = b.dataset.filter;
                render();
                return
            }
            if (b.dataset.req) {
                drawReq(b.dataset.req);
                return
            }
            if (b.dataset.issue) {
                issueDetail(b.dataset.issue);
                return
            }
            if (b.dataset.progress) {
                progressForm(b.dataset.progress);
                return
            }
            if (b.dataset.newchange) {
                changeForm(b.dataset.newchange);
                return
            }
            if (b.dataset.followreq) {
                followForm(b.dataset.followreq);
                return
            }
            if (b.dataset.issuefollow) {
                followForm(b.dataset.issuefollow, true);
                return
            }
            if (b.dataset.acceptrequest) {
                await act('acceptance', b.dataset.acceptrequest);
                drawReq(b.dataset.acceptrequest);
                toast('已提交验收请求');
                return
            }
            if (b.dataset.requestclose) {
                const i = db.issues.find(x => x.id === b.dataset.requestclose);
                modal('申请关闭事项', `<div class="formgrid"><label class="full">处理结果与关闭依据<textarea name="resolution" required rows="4"></textarea></label><label>确认人<input readonly value="周经理"></label></div>`, async f => {
                    await act('close-issue', i.id, {
                        resolution: f.get('resolution')
                    });
                    toast('关闭申请已提交');
                    setTimeout(() => issueDetail(i.id), 0)
                }, '提交关闭申请');
                return
            }
            if (b.dataset.change) {
                const c = db.changes.find(x => x.id === b.dataset.change);
                current = null;
                const pending = c.status === '待确认';
                const color = pending ? 'amber' : c.status === '已批准' ? 'green' : 'red';
                const message = pending ? '等待项目经理确认。' : c.status === '已批准' ? '变更已生效，可在关联需求中核对当前承诺。' : '申请已驳回，原交付承诺继续有效。';
                openDrawer('交付变更申请', c.id, `<div class="meta"><div><span>关联需求</span><button class="text" data-req="${c.req}">${esc(rq(c.req).name)}</button></div><div><span>申请人</span><p>${esc(c.by)}</p></div><div><span>变更类型</span><p>${c.field==='ddl'?'调整硬性 DDL':'加入本期范围'}</p></div><div><span>确认人</span><p>${c.approver||'周经理'}</p></div><div><span>当前承诺</span><p>${rq(c.req).ddl}</p></div><div><span>申请值</span><p>${c.field==='ddl'?c.value:'加入本期'}</p></div></div><div class="section"><h3>原因与影响</h3><p class="small">${esc(c.reason)}</p></div><div class="section"><h3>处理状态</h3><p>${tag(c.status,color)}</p><p class="small muted" style="margin-top:12px">${message}</p></div>`, tag(c.status, color));
                return
            }
            if (b.dataset.release !== undefined) {
                const r = db.releases[Number(b.dataset.release)];
                current = null;
                openDrawer('发布回执', pr(r.p).name, `<div class="meta"><div><span>回执版本</span><p>${esc(r.version)}</p></div><div><span>发布结果</span><p>${tag(r.result,r.result==='成功'?'green':'red')}</p></div><div><span>环境</span><p>${esc(r.environment)}</p></div><div><span>发布日期</span><p>${esc(r.date)}</p></div></div><div class="section"><h3>实际包含需求</h3>${r.reqs.map(id=>`<div class="item"><button class="text" data-req="${id}">${id} ${esc(rq(id).name)}</button></div>`).join('')}</div><div class="section"><h3>项目当前正式版本</h3><p>${esc(pr(r.p).version)}</p></div>`, tag(r.result, r.result === '成功' ? 'green' : 'red'));
                return
            }
            switch (b.dataset.do) {
                case 'new-req':
                    newReq();
                    break;
                case 'new-issue':
                    issueForm();
                    break;
                case 'new-change':
                    changeForm();
                    break;
                case 'close-modal':
                    $('modal').close();
                    break;
                case 'report':
                    reportModal();
                    break;
                case 'retry-legacy':
                    await api('/api/sync/retry', {
                        method: 'POST'
                    });
                    await refresh();
                    toast('已重试，请核对同步结果');
                    break;
                case 'sync-now':
                    await api('/api/workspace/sync', {
                        method: 'POST'
                    });
                    await refresh();
                    toast('后台同步已启动');
                    break;
                case 'connection-detail':
                    modal('飞书连接与同步规则', `<div class="notice">负责人在飞书更新协作记录，Web 看板汇总进展。新建与修改先保存本地，再进入同步队列；每 60 秒同步一次。两端同时修改时保留双方数据并提示冲突。当前同步方式需要 API 授权，浏览器登录不会自动完成连接。</div><p>当前为本机项目运营工作台。飞书负责日常协作与确认记录，看板负责跨表汇总与规则校验。</p><p class="small muted">正式版本和发布结果由带令牌的发布回执更新；发布成功不代表需求已通过业务验收。</p>`, () => {}, '关闭');
                    break
            }
        } catch (err) {
            toast(err.message)
        }
    });

    document.addEventListener('input', e => {
        if (e.target.id === 'req-search') {
            search = e.target.value;
            $('req-rows').innerHTML = requirementRows()
        }
    });
    document.addEventListener('change', e => {
        if (e.target.id === 'scope') {
            scope = e.target.value;
            render()
        }
        if (e.target.id === 'req-status') {
            statusFilter = e.target.value;
            $('req-rows').innerHTML = requirementRows()
        }
        if (e.target.id === 'req-owner') {
            ownerFilter = e.target.value;
            $('req-rows').innerHTML = requirementRows()
        }
    });
    $('global-search').onsubmit = e => {
        e.preventDefault();
        const q = $('global-input').value;
        go('requirements');
        search = q;
        render()
    };
    $('drawer-close').onclick = closeDrawer;
    $('drawer').onclick = e => {
        if (e.target === $('drawer')) closeDrawer()
    };
    document.addEventListener('keydown', e => {
        if (e.key === 'Escape' && !$('modal').open) closeDrawer();
        if (e.key === 'Tab' && !$('drawer').hidden && !$('modal').open) {
            const all = [...$('drawer').querySelectorAll('button:not(:disabled),a,input:not(:disabled),select,textarea')];
            const first = all[0],
                last = all.at(-1);
            if (e.shiftKey && document.activeElement === first) {
                e.preventDefault();
                last.focus()
            } else if (!e.shiftKey && document.activeElement === last) {
                e.preventDefault();
                first.focus()
            }
        }
    });
    refresh().catch(e => {
        $('content').innerHTML = '<h1>暂时无法读取台账</h1><p>请确认本地服务正常，刷新页面重试。</p>';
        toast(e.message)
    });
    setInterval(async () => {
        if (db && !$('modal').open && $('drawer').hidden) {
            try {
                await refresh()
            } catch {}
        }
    }, 15000);
})();