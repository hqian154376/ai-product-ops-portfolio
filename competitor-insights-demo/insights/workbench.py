"""Persistent research tasks, human checkpoints, and immutable report versions."""
import copy
import csv
import io
import json
import re
import threading
import uuid
from contextlib import closing
from datetime import datetime, timezone
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from . import analysis, catalog, workbench_tools as net

KINDS = {'直接竞品', '替代方案', '参考产品'}
LOCKS = {}; LOCK_GUARD = threading.Lock()


def stamp():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def uid(prefix):
    return prefix + '-' + uuid.uuid4().hex[:10].upper()


def initialize(path):
    with closing(catalog.connect(path)) as db, db:
        db.execute('CREATE TABLE IF NOT EXISTS workbench_tasks(id TEXT PRIMARY KEY, revision INTEGER NOT NULL, body TEXT NOT NULL)')


def all_tasks(path):
    with closing(catalog.connect(path)) as db:
        return [json.loads(r['body']) for r in db.execute('SELECT body FROM workbench_tasks ORDER BY rowid DESC')]


def read(path, task_id):
    with closing(catalog.connect(path)) as db:
        row = db.execute('SELECT body FROM workbench_tasks WHERE id=?', (task_id,)).fetchone()
    if not row:
        raise HTTPException(404, '研究任务不存在。')
    return json.loads(row['body'])


def save(path, task, expected=None):
    task['updated_at'] = stamp()
    task['revision'] = (expected or 0) + 1
    body = json.dumps(task, ensure_ascii=False)
    with closing(catalog.connect(path)) as db, db:
        if expected is None:
            db.execute('INSERT INTO workbench_tasks VALUES(?,?,?)', (task['id'], task['revision'], body))
        else:
            changed = db.execute('UPDATE workbench_tasks SET revision=?,body=? WHERE id=? AND revision=?',
                                 (task['revision'], body, task['id'], expected)).rowcount
            if not changed:
                raise HTTPException(409, '任务已在其他页面更新，请刷新后重试。')
    return task


class Brief(BaseModel):
    model_config = ConfigDict(extra='forbid',str_strip_whitespace=True)
    title: str = Field(min_length=2, max_length=100)
    question: str = Field(min_length=5, max_length=3000)
    users: str = Field(min_length=1, max_length=500)
    job: str = Field(min_length=1, max_length=1200)
    goal: str = Field(min_length=1, max_length=1000)
    topic: str = Field(default='workflow', pattern='^(workflow|export|custom)$')
    minutes: int = Field(default=90, ge=20, le=480)
    budget: int = Field(default=3, ge=2, le=6)
    exclusions: str = Field(default='不推断用户偏好、业务收益或开发排期。', max_length=1500)
    stopRule: str = Field(default='覆盖主要解法或达到研究预算。', max_length=1000)


class Command(BaseModel):
    revision: int = Field(ge=1)
    data: dict = Field(default_factory=dict)


def required(data, name, maximum=3000):
    value = data.get(name)
    if not isinstance(value, str) or not value.strip() or len(value) > maximum:
        raise catalog.InputError(f'{name} 需填写有效文字（最多 {maximum} 字）。')
    return value.strip()


def find(items, key):
    result = next((x for x in items if x['id'] == key), None)
    if result is None:
        raise catalog.InputError('记录不在当前研究范围内。')
    return result


def selected(t):
    return [p for p in t['pool'] if p['selected']]


def approved(t):
    ids = {p['id'] for p in selected(t)}
    return [e for e in t['evidence'] if e['product'] in ids and e['status'] == 'approved']


def invalidate(t):
    t['scopeConfirmed'] = False; t['planConfirmed'] = False
    t['scopeRevision'] += 1; t['changed'] = bool(t['reports'])


def log(t, title):
    t['activities'].insert(0, {'title': title, 'time': stamp()})
    t['activities'] = t['activities'][:100]


def create(path, brief):
    t = dict(id=uid('RS'), **brief.model_dump(), pool=[], evidence=[], walks=[], reports=[], monitors=[], events=[], activities=[],
             scopeConfirmed=False, scopeRevision=1, planConfirmed=False, planSelection=['SELF'], archivedWalks=[],
             changed=False, viewReport=None, gaps=[], dimensions=[], model_trace=[], searches=[], created_at=stamp(), v2=True)
    log(t, '创建研究任务')
    t['dimensions'] = dimensions(t)
    return save(path, t)


def dimensions(t):
    return t['dimensions'] or [{'key': 'path', 'label': '核心流程', 'question': t['question']},
                               {'key': 'continuity', 'label': '任务衔接', 'question': t['job']},
                               {'key': 'constraints', 'label': '条件与限制', 'question': '哪些限制尚未核实？'}]


def discover(t, config, client):
    allowed = set(); search_log = []
    def dispatch(name, args):
        if name != 'search_web' or set(args) != {'query'}:
            raise analysis.ModelError('发现阶段只允许任务相关的公开搜索。')
        results = net.search_web(args['query'])
        allowed.update(r['url'] for r in results)
        search_log.append({'query': args['query'], 'results': results, 'at': stamp()})
        return results
    instruction = '''你是竞品研究员。根据目标用户与核心任务搜索候选产品，必须调用 search_web。
不要只搜索标题全文，尝试任务同义词与英文产品类别。只推荐与任务相关的具体产品，解释纳入依据。
优先原厂官网与官方帮助文档，剔除镜像、下载站、广告及转载；同一产品只保留一条。搜索失败可换词重试，不得编造结果。
最终 JSON：{"candidates":[{"name":"产品名","url":"搜索结果中实际出现的URL","kind":"直接竞品/替代方案/参考产品","summary":"定位","fit":"与任务关系","flow":"文档已知流程或待确认","why":"走查需核实什么","priority":"高/中/低"}],"dimensions":[{"key":"ascii_key","label":"对比维度","question":"需核对的问题"}],"gaps":[{"id":"G01","title":"未知点","impact":"对判断的影响","focus":"观察项","task":"统一任务建议","priority":"高/中"}]}。
候选最多8款。所有url必须逐字来自本轮搜索结果；搜索摘要仅作发现依据，不称为操作实测。维度按问题设置3至6项，不能固定套用。'''
    result, trace = net.model_run(config, client, instruction, {k: t[k] for k in ('question','users','job','goal','exclusions','stopRule')},
        [net.schema('search_web','搜索与研究任务相关的公开产品资料', {'query': {'type':'string'}}, ['query'])], dispatch)
    candidates = result.get('candidates')
    if not isinstance(candidates, list) or not 1 <= len(candidates) <= 8:
        raise analysis.ModelError('未得到有效候选，任务未变更，请重试或手动添加。')
    additions = []
    for p in candidates:
        if not isinstance(p, dict) or p.get('url') not in allowed or p.get('kind') not in KINDS:
            raise analysis.ModelError('候选缺少有效搜索出处，未保存。')
        for key in ('name', 'summary', 'fit', 'flow', 'why'):
            required(p, key, 1200)
        host=urlsplit(p['url']).hostname or ''
        canonical=re.sub(r'^(?:www|docs|help|support|manual)\.', '',host)
        if canonical in ('github.com','gitlab.com','huggingface.co','apps.apple.com','play.google.com'):
            canonical += '/'+ '/'.join(urlsplit(p['url']).path.strip('/').split('/')[:2])
        matching=next((old for old in [*t['pool'],*additions] if old.get('canonical')==canonical or old['name'].casefold()==p['name'].casefold()),None)
        if matching:
            matching.setdefault('sources',[matching['url']])
            if p['url'] not in matching['sources']:matching['sources'].append(p['url'])
        else:
            additions.append({**{k:p[k] for k in ('name','url','kind','summary','fit','flow','why')},
                              'priority': p.get('priority') if p.get('priority') in ('高','中','低') else '中',
                              'id': uid('P'), 'selected': p['kind'] != '参考产品', 'provenance':'search', 'found_at':stamp(),
                              'canonical':canonical,'sources':[p['url']]})
    dims = result.get('dimensions', [])
    if not isinstance(dims, list) or not 1 <= len(dims) <= 6 or any(not isinstance(d,dict) or not all(isinstance(d.get(k),str) and d[k] for k in ('key','label','question')) for d in dims):
        raise analysis.ModelError('研究维度无效，未保存。')
    if len({d['key'] for d in dims})!=len(dims) or any(not re.fullmatch(r'[A-Za-z][A-Za-z0-9_]{0,49}',d['key']) or d['key'] in ('constructor','prototype') for d in dims):
        raise analysis.ModelError('研究维度编号无效或重复。')
    gaps = result.get('gaps', [])
    if not isinstance(gaps,list) or len(gaps)>8 or any(not isinstance(g,dict) or not all(isinstance(g.get(k),str) for k in ('id','title','impact','focus','task','priority')) for g in gaps):
        raise analysis.ModelError('研究缺口结构无效，未保存。')
    if any(not re.fullmatch(r'G[0-9]{1,3}',g['id']) for g in gaps):raise analysis.ModelError('研究缺口编号无效。')
    t['pool'].extend(additions); t['dimensions'] = dims; t['gaps'] = gaps
    t['searches'].extend(search_log); t['model_trace'].extend(trace); invalidate(t)
    log(t, f'实际搜索 {len(search_log)} 次，新增 {len(additions)} 个候选')


def collection(t, fetcher=None, only=None):
    fetcher=fetcher or net.fetch_source
    failures = 0
    for p in selected(t):
        if only and p['id'] != only: continue
        source_urls=list(dict.fromkeys(p.get('sources') or [p['url']]))[:3]
        for source_url in source_urls:
            failures += collect_one(t, p, source_url, fetcher)
    log(t, f'采集完成，失败 {failures} 项；原文未变化时复用已有快照')


def collect_one(t, p, source_url, fetcher):
    try:
        page = fetcher(source_url)
        previous = [e for e in t['evidence'] if e['product'] == p['id'] and e.get('origin') == source_url and e['status'] != 'failed']
        if any(e.get('digest') == page['digest'] for e in previous):
            p['last_checked'] = stamp(); return 0
        t['evidence'].append(dict(id=uid('E'), product=p['id'], title=page['title'], kind='官方/公开网页', version='未确认版本',
            status='pending', excerpt=page['body'][:1200], body=page['body'], source=page['url'], origin=source_url,
            digest=page['digest'], date=stamp(), published=page.get('published'), previous=previous[-1]['id'] if previous else None,
            direction='unknown', judgmentTarget='', facts={}, fetched=True))
        p['last_checked'] = stamp()
        return 0
    except (catalog.InputError, ValueError) as exc:
        t['evidence'].append(dict(id=uid('E'), product=p['id'], title=p['name']+' 采集失败', kind='采集记录',
            version='未知', status='failed', excerpt='', body='', source=source_url, origin=source_url, date=stamp(),
            error=str(exc), facts={}, direction='unknown', judgmentTarget=''))
        return 1


def make_plan(t):
    choices = [dict(id='SELF', name='本产品', kind='自身基线', fit='必选', representation='当前产品流程', gap=' / '.join(g['id'] for g in t['gaps']) or '任务基线', impact='建立相同任务的自身基线', minutes=20)]
    flows = set()
    for p in sorted(selected(t), key=lambda p: (p['kind']!='直接竞品', p['priority']!='高')):
        duplicate = p['flow'] in flows; flows.add(p['flow'])
        choices.append(dict(id=p['id'], name=p['name'], kind=p['kind'], fit='高' if p['kind']=='直接竞品' else '中',
            representation=p['flow'], gap=' / '.join(g['id'] for g in t['gaps'][:2]) or '操作体验待核实',
            impact=p['why'] + ('；已选解法相近，预算不足时暂缓' if duplicate else '；补充一种解决方式'), minutes=25, duplicate=duplicate))
    chosen = ['SELF']; spent=20
    for p in sorted(choices[1:], key=lambda c: c.get('duplicate', False)):
        if len(chosen)<t['budget'] and spent+p['minutes']<=t['minutes']:
            chosen.append(p['id']); spent+=p['minutes']
    t['planChoices'] = choices; t['planSelection'] = chosen; t['planConfirmed'] = False


def extract_facts(t, config, client):
    inputs = approved(t)
    if not inputs: raise catalog.InputError('请先确认原文资料。')
    opened = set()
    def dispatch(name, args):
        if name!='open_evidence' or set(args)!= {'ids'} or not isinstance(args['ids'],list) or len(args['ids'])>8:
            raise analysis.ModelError('证据读取参数无效。')
        rows=[]
        for eid in args['ids']:
            e=find(inputs,eid); opened.add(eid)
            rows.append({k:e.get(k) for k in ('id','product','excerpt','version','kind','direction')})
        return rows
    result, trace = net.model_run(config,client,'''按本轮研究维度提取已确认原文，必须先open_evidence。
返回JSON {"facts":[{"evidence_id":"E编号","dimension":"维度key","text":"简短归纳","quote":"该excerpt中的连续原文"}],"remaining_gaps":[{"id":"G01","title":"仍未解决的问题","impact":"影响","focus":"待观察项","task":"具体走查任务","priority":"高/中"}]}。
remaining_gaps按已打开原文更新，不保留已经取得原文的旧缺口；尚未实际测试的体验问题仍列为缺口。
每条归纳必须有原文支持。缺失不等于不支持。资料不说明的维度不输出，不把官网称述写成实测。''',
        {'question':t['question'],'dimensions':dimensions(t),'available':[{'id':e['id'],'product':e['product']} for e in inputs]},
        [net.schema('open_evidence','打开本任务已经确认的原文',{'ids':{'type':'array','items':{'type':'string'},'maxItems':8}},['ids'])],dispatch)
    rows=result.get('facts'); valid_keys={d['key'] for d in dimensions(t)}
    if not isinstance(rows,list) or len(rows)>100: raise analysis.ModelError('提取结果无效。')
    for row in rows:
        if not isinstance(row,dict) or row.get('evidence_id') not in opened or row.get('dimension') not in valid_keys:
            raise analysis.ModelError('提取结果引用未读取的资料或越界维度。')
        e=find(inputs,row['evidence_id']); quote=required(row,'quote',1200)
        if quote not in e['excerpt']: raise analysis.ModelError('提取的引文不属于已确认原文。')
        required(row,'text',600)
    for row in rows:
        find(t['evidence'],row['evidence_id'])['facts'][row['dimension']]={'text':row['text'],'quote':row['quote']}
    gaps=result.get('remaining_gaps')
    if gaps is not None:
        if not isinstance(gaps,list) or len(gaps)>8 or any(not isinstance(g,dict) or not all(isinstance(g.get(k),str) for k in ('id','title','impact','focus','task','priority')) or not re.fullmatch(r'G[0-9]{1,3}',g['id']) for g in gaps):
            raise analysis.ModelError('更新的研究缺口结构无效，未保存。')
        t['gaps']=gaps
    t['model_trace'].extend(trace); log(t,f'模型提取 {len(rows)} 条有原文支持的对比信息')
    t['changed']=bool(t['reports'])


def report(t, config, client):
    if not t['scopeConfirmed']: raise catalog.InputError('范围已变化，请先重新确认。')
    evidence=approved(t); walks=[w for w in t['walks'] if w['status']=='done']; opened=set()
    if not evidence: raise catalog.InputError('请先确认来源资料。')
    def dispatch(name,args):
        if name=='read_scope' and args=={}:
            return {'products':selected(t),'dimensions':dimensions(t),'gaps':t['gaps'],'exclusions':t['exclusions']}
        if name=='read_walks' and args=={}:
            opened.update(w['id'] for w in walks); return walks
        if name=='find_evidence' and args=={}:
            return [{k:e.get(k) for k in ('id','title','product','kind','version','direction','judgmentTarget')} for e in evidence]
        if name=='open_evidence' and set(args)=={'ids'} and isinstance(args['ids'],list) and len(args['ids'])<=8:
            rows=[]
            for eid in args['ids']:
                e=find(evidence,eid); opened.add(eid); rows.append({k:e.get(k) for k in ('id','product','kind','excerpt','version','facts','direction','judgmentTarget')})
            return rows
        raise analysis.ModelError('模型请求了越界研究工具。')
    schemas=[net.schema('read_scope','读取研究范围与缺口',{}),net.schema('read_walks','读取已完成走查原始记录',{}),net.schema('find_evidence','查看可读资料目录',{}),
             net.schema('open_evidence','打开证据原文',{'ids':{'type':'array','items':{'type':'string'},'maxItems':8}},['ids'])]
    prompt='''你是竞品研究员，回答本轮产品研究问题。先查看范围和证据，再打开原文；有走查时调用read_walks。
返回JSON {"finding":"直接回答研究问题的摘要","suggestion":"机制借鉴建议","limit":"局限与未覆盖项","judgments":[{"id":"J01","title":"简明判断","answer":"判断与取舍","support":["读取过的E编号"],"counter":["读取过的相反E编号"],"walkIds":["读取过的W编号"],"unknown":"适用条件与证据缺口","status":"文档待验证/已有操作记录/待核实"}]}。
2至6条判断。只有真正打开过的原文和走查可以引用。每条至少有一种引用；不能编造编号。
官网声明、人工资料和走查分别说明；无走查不能称操作实测。少量走查不能推断全部用户偏好、留存或收益，不决定排期。发现矛盾须列counter和局限。建议围绕最初问题，可以是暂不跟进或继续研究。资料缺少时坦诚说明。'''
    result, trace=net.model_run(config,client,prompt,{k:t[k] for k in ('question','users','job','goal','exclusions')},schemas,dispatch,rounds=7)
    js=result.get('judgments')
    if not isinstance(js,list) or not 1<=len(js)<=6: raise analysis.ModelError('研究判断结构无效。')
    for key in ('finding','suggestion','limit'): required(result,key,8000)
    eid={e['id'] for e in evidence}; wid={w['id'] for w in walks}; used=set(); seen_ids=set()
    for j in js:
        for key in ('id','title','answer','unknown','status'): required(j,key,6000)
        if not re.fullmatch(r'J[0-9]{1,3}',j['id']) or j['id'] in seen_ids: raise analysis.ModelError('判断编号格式无效或重复。')
        seen_ids.add(j['id'])
        for key,allowed in (('support',eid),('counter',eid),('walkIds',wid)):
            ids=j.get(key)
            if not isinstance(ids,list) or not all(isinstance(x,str) for x in ids) or not set(ids)<=allowed.intersection(opened):
                raise analysis.ModelError('报告引用未经读取或不属于本轮的证据，未保存。')
            used.update(ids)
        if not j['support'] and not j['counter'] and not j['walkIds']: raise analysis.ModelError('报告判断缺少依据，未保存。')
        if set(j['support']) & set(j['counter']):raise analysis.ModelError('同一判断的支持与相反材料不可重复，未保存。')
    # Enforce inclusion of confirmed counter-material if a relevant prior judgment is targeted.
    for e in evidence:
        if e.get('direction')=='contradict' and e.get('judgmentTarget') in seen_ids:
            j=next(j for j in js if j['id']==e['judgmentTarget'])
            if e['id'] not in j['counter']: raise analysis.ModelError('报告遗漏已确认的相反材料，请重试或先核对判断关联。')
    snapshot=dict(version=len(t['reports'])+1,question=t['question'],title=t['title'],topic=t['topic'],job=t['job'],
        exclusions=t['exclusions'],scopeRevision=t['scopeRevision'],products=copy.deepcopy(selected(t)),
        dimensions=copy.deepcopy(dimensions(t)),gaps=copy.deepcopy(t['gaps']),
        refs=sorted(used&eid),evidence=copy.deepcopy(evidence),walks=copy.deepcopy(walks),
        judgments=js,finding=result['finding'],suggestion=result['suggestion'],limit=result['limit'],
        done=bool(walks),approved=False,note='',created_at=stamp(),model=config.get('LLM_MODEL'),
        trace=trace,counts={'materials':len({e.get('origin') or e['id'] for e in evidence if e['id'] in opened}),
                            'excerpts':len(opened&eid),'citations':len(used)},scopeChanged=False)
    t['reports'].append(snapshot); t['viewReport']=snapshot['version']; t['changed']=False
    for event in t['events']:
        if event['reviewed'] and not event.get('resolvedVersion'): event['resolvedVersion']=snapshot['version']
    t['model_trace'].extend(trace); log(t,'保存真实模型研究报告 V'+str(snapshot['version']))


def operate(t, action, d, config, client):
    if action=='brief':
        values={**{k:t[k] for k in Brief.model_fields},**d}
        t.update(Brief.model_validate(values).model_dump()); invalidate(t)
    elif action=='discover': discover(t,config,client)
    elif action in ('add_product','edit_product'):
        kind=d.get('kind')
        if not isinstance(kind,str) or kind not in KINDS: raise catalog.InputError('竞品关系分类无效。')
        url=net.public_url(required(d,'url',2000))
        fields=dict(name=required(d,'name',100),kind=kind,url=url,fit=required(d,'fit',1200),
            summary=str(d.get('summary','手动添加'))[:500],flow=str(d.get('flow','待确认'))[:600],why=str(d.get('why','关键操作待核实'))[:600])
        if action=='add_product':t['pool'].append(dict(id=uid('P'),**fields,priority='高',selected=True,provenance='manual',sources=[url]))
        else:
            p=find(t['pool'],d.get('id'));p.update(fields);p['sources']=[url];p['refined_at']=stamp()
        invalidate(t)
    elif action=='scope':
        ids=d.get('selected')
        if not isinstance(ids,list) or not all(isinstance(x,str) for x in ids) or not set(ids)<={p['id'] for p in t['pool']}:
            raise catalog.InputError('研究对象不属于当前任务。')
        for p in t['pool']:p['selected']=p['id'] in ids
        invalidate(t)
    elif action=='confirm_scope':
        if not selected(t):raise catalog.InputError('至少纳入一个对象。')
        t['scopeConfirmed']=True
    elif action=='collect':
        if not t['scopeConfirmed']:raise catalog.InputError('请先确认研究范围。')
        collection(t)
    elif action=='manual':
        p=find(t['pool'],d.get('product'))
        if not p['selected']:raise catalog.InputError('资料对象未纳入范围。')
        text=required(d,'excerpt',12000); direction=d.get('direction','unknown')
        if direction not in ('unknown','support','contradict'):raise catalog.InputError('证据方向无效。')
        t['evidence'].append(dict(id=uid('E'),product=p['id'],title=required(d,'title',200),source=required(d,'source',2000),
            origin=d.get('origin') or required(d,'source',2000),kind='人工资料',version=d.get('version','未确认版本')[:100],status='pending',
            excerpt=text[:3000],body=text,date=stamp(),facts={},direction=direction,judgmentTarget=d.get('judgmentTarget','')[:100],fetched=False))
    elif action=='approve':
        e=find(t['evidence'],d.get('id'))
        if e['status']=='failed':raise catalog.InputError('失败来源没有原文，请人工补充。')
        excerpt=d.get('excerpt',e['excerpt'])
        if not isinstance(excerpt,str) or not 10<=len(excerpt)<=3000 or excerpt not in e['body']:
            raise catalog.InputError('摘录必须是来源正文中 10 到 3000 字的连续原文。')
        e['excerpt']=excerpt;e['status']='approved'
        t['changed']=bool(t['reports'])
    elif action=='import_csv':
        text=required(d,'csv',2_000_000).lstrip('\ufeff')
        try:
            reader=csv.DictReader(io.StringIO(text),strict=True)
            expected=['证据编号','产品编号','标题','来源类型','版本','来源','取得时间','原文','方向','关联判断']
            if reader.fieldnames!=expected:raise ValueError
            rows=list(reader)
            if not 1<=len(rows)<=500:raise ValueError
            allowed={p['id'] for p in selected(t)}
            staged=[]
            for r in rows:
                if None in r or None in r.values() or r['产品编号'] not in allowed or not 10<=len(r['原文'])<=3000 or not re.fullmatch(r'[A-Za-z0-9_-]{1,100}',r['证据编号']):
                    raise ValueError
                existing=next((e for e in [*t['evidence'],*staged] if e['id']==r['证据编号']),None)
                if existing:
                    if existing['excerpt']!=r['原文'] or existing['product']!=r['产品编号']:raise ValueError
                    continue
                staged.append(dict(id=r['证据编号'],product=r['产品编号'],title=r['标题'],kind='CSV导入 · '+r['来源类型'],
                    version=r['版本'],source=r['来源'],origin=r['来源'],date=r['取得时间'],excerpt=r['原文'],body=r['原文'],
                    direction=r['方向'] if r['方向'] in ('unknown','support','contradict') else 'unknown',judgmentTarget=r['关联判断'],status='pending',facts={},fetched=False))
            t['evidence'].extend(staged)
        except (csv.Error, ValueError):
            raise catalog.InputError('CSV 表头、行内容、对象编号或证据编号有冲突，未导入。跨任务请先登记并映射产品编号。') from None
    elif action=='extract':extract_facts(t,config,client)
    elif action=='plan':
        if not approved(t):raise catalog.InputError('请先确认来源资料。')
        make_plan(t)
    elif action=='confirm_plan':
        if not t['scopeConfirmed'] or not approved(t):raise catalog.InputError('请先确认当前范围与资料。')
        choices=t.get('planChoices',[]); ids=d.get('selected')
        if not isinstance(ids,list) or not all(isinstance(x,str) for x in ids) or len(ids)!=len(set(ids)) or 'SELF' not in ids or len(ids)<2:
            raise catalog.InputError('需要本产品基线和至少一个外部对象，不能重复。')
        chosen=[find(choices,pid) for pid in ids]
        if len(chosen)>t['budget'] or sum(p['minutes'] for p in chosen)>t['minutes']:
            raise catalog.InputError('选择超出对象数量或时间预算。')
        old=t['walks']; t['archivedWalks'].extend(w for w in old if w['product'] not in ids)
        t['walks']=[next((w for w in old if w['product']==p['id']),None) or dict(id=uid('W'),product=p['id'],name=p['name'],
            reason=p['impact'],gap=p['gap'],version='待填写',status='todo',result='',time=p['minutes'],job=t['job']) for p in chosen]
        t['planSelection']=ids;t['planConfirmed']=True
    elif action=='walk':
        if not t['planConfirmed']:raise catalog.InputError('走查计划已变化，请先确认。')
        w=find(t['walks'],d.get('id'))
        if d.get('start'):
            w['status']='progress'
        else:
            w.update(version=required(d,'version',100),conditions=required(d,'conditions',1500),result=required(d,'result',6000),
                     attachment=d.get('attachment','')[:1000],status='done',recorded_at=stamp())
            t['changed']=bool(t['reports'])
    elif action=='report':report(t,config,client)
    elif action=='review':
        r=next((r for r in t['reports'] if r['version']==d.get('version')),None)
        if not r:raise catalog.InputError('报告版本不存在。')
        r['note']=required(d,'note',5000);r['approved']=True;r['reviewed_at']=stamp()
    elif action=='monitor':
        r=next((r for r in t['reports'] if r['version']==d.get('version')),None)
        if not r:raise catalog.InputError('报告不存在。')
        j=find(r['judgments'],d.get('judgmentId')); p=find(r['products'],d.get('product'))
        frequency=d.get('frequency','手动')
        if frequency not in ('手动','每周','每两周'):raise catalog.InputError('监测频率无效。')
        sources=[e for e in r['evidence'] if e['product']==p['id'] and e.get('digest')]
        if not sources:raise catalog.InputError('此产品没有可监测的网页快照，请先采集并生成报告。')
        source=next((e for e in sources if e['id']==d.get('source')),sources[-1])
        t['monitors'].append(dict(id=uid('MON'),title=required(d,'title',300),product=p['id'],url=source.get('origin') or source['source'],claim=j['answer'],
            judgmentId=j['id'],version=r['version'],frequency=frequency,paused=False,last_checked=None))
    elif action=='toggle_monitor':
        m=find(t['monitors'],d.get('id'));m['paused']=not m['paused']
    elif action=='check':
        for m in t['monitors']:
            if m['paused']:continue
            if d.get('monitor_ids') is not None and m['id'] not in d['monitor_ids']:continue
            m['last_checked']=stamp()
            previous=[e for e in t['evidence'] if e['product']==m['product'] and e.get('origin')==m['url'] and e.get('digest') and e['status']!='failed']
            try:
                page=net.fetch_source(m['url']);m['last_checked']=stamp();m['error']=''
                if not previous:
                    m['error']='缺少采集基线，请先采集该产品来源。';continue
                if page['digest']==previous[-1]['digest']:continue
                eid=uid('E');t['evidence'].append(dict(id=eid,product=m['product'],title=page['title'],source=page['url'],origin=m['url'],
                    kind='网页更新',version='新版本待确认',status='pending',body=page['body'],excerpt=page['body'][:1200],digest=page['digest'],
                    date=stamp(),facts={},direction='unknown',judgmentTarget=m['judgmentId'],previous=previous[-1]['id']))
                t['events'].insert(0,dict(id=uid('CH'),monitor=m['id'],product=m['product'],judgmentId=m['judgmentId'],version=m['version'],
                    title='来源正文变化，关联判断待复核',before=m['claim'],after=page['body'][:700],newEvidence=eid,reviewed=False,result='',digest=page['digest']))
                t['changed']=True
            except catalog.InputError as exc:m['error']=str(exc)
    elif action=='retest':
        e=find(t['events'],d.get('id')); source=find(t['evidence'],e['newEvidence'])
        if source['status']!='approved':raise catalog.InputError('请先确认本次变化的来源原文。')
        result=required(d,'result',6000);version=required(d,'version',100);conditions=required(d,'conditions',1500)
        e.update(result=result,reviewed=True,version_tested=version,conditions=conditions,recorded_at=stamp())
        existing=next((w for w in t['walks'] if w.get('event')==e['id']),None)
        if existing:existing.update(result=result,version=version,conditions=conditions)
        else:t['walks'].append(dict(id=uid('W'),product=e['product'],name=find(t['pool'],e['product'])['name'],reason='针对性复验',
            version=version,conditions=conditions,result=result,status='done',event=e['id'],attachment='',time=0))
    else:raise HTTPException(404,'未知操作。')
    log(t,{'approve':'确认原文','confirm_scope':'确认研究范围','confirm_plan':'确认走查计划','walk':'更新走查记录','review':'人工复核报告','monitor':'建立判断监测','retest':'保存针对性复验'}.get(action,'完成操作：'+action))
    return t


def export_csv(t, kind):
    out=io.StringIO(newline=''); w=csv.writer(out)
    def safe(value):
        text=str(value or '')
        return "'"+text if text.lstrip().startswith(('=','+','-','@')) else text
    if kind=='evidence':
        w.writerow(['证据编号','产品编号','标题','来源类型','版本','来源','取得时间','原文','方向','关联判断'])
        for e in approved(t):w.writerow([safe(e.get(k)) for k in ('id','product','title','kind','version','source','date','excerpt','direction','judgmentTarget')])
    elif kind=='matrix':
        ds=dimensions(t);w.writerow(['产品','关系','流程',*[d['label'] for d in ds]])
        for p in selected(t):
            cells=[]
            for d in ds:
                facts=[e['facts'][d['key']]['text']+' ['+e['id']+']' for e in approved(t) if e['product']==p['id'] and d['key'] in e.get('facts',{})]
                cells.append('；'.join(facts) or '未知 / 待核实')
            w.writerow([safe(v) for v in (p['name'],p['kind'],p['flow'],*cells)])
    else:raise HTTPException(404,'导出类型不存在。')
    return '\ufeff'+out.getvalue()


def make_router(path, config):
    router=APIRouter(prefix='/api/workbench')
    @router.get('/tasks')
    def listing():return {'tasks':all_tasks(path),'mode':analysis.setting(config),'model':config.get('LLM_MODEL')}
    @router.post('/tasks',status_code=201)
    def new_task(data:Brief):return create(path,data)
    @router.get('/tasks/{task_id}')
    def detail(task_id:str):return read(path,task_id)
    @router.post('/tasks/{task_id}/{action}')
    def command(task_id:str,action:str,data:Command,request:Request):
        with LOCK_GUARD:lock=LOCKS.setdefault((str(path),task_id),threading.Lock())
        if not lock.acquire(blocking=False):raise HTTPException(409,'此任务正在执行操作，请稍后再试。')
        try:
            t=read(path,task_id)
            if t['revision']!=data.revision:raise HTTPException(409,'任务已变更，请刷新后重试。')
            try:operate(t,action,data.data,config,request.app.state.model_client)
            except ValidationError:raise catalog.InputError('任务字段格式无效。') from None
            return save(path,t,data.revision)
        finally:lock.release()
    @router.get('/tasks/{task_id}/export/{kind}')
    def export(task_id:str,kind:str):
        return PlainTextResponse(export_csv(read(path,task_id),kind),media_type='text/csv',headers={'Content-Disposition':f'attachment; filename="{kind}.csv"'})
    @router.get('/tasks/{task_id}/reports/{version}/export')
    def report_export(task_id:str,version:int):
        t=read(path,task_id);r=next((r for r in t['reports'] if r['version']==version),None)
        if not r:raise HTTPException(404,'报告不存在。')
        lines=['# '+r['title'],'','研究问题：'+r['question'],'版本：'+str(version),'模型：'+str(r['model']),'',r['finding']]
        for j in r['judgments']:lines+=['','## '+j['id']+' '+j['title'],j['answer'],'支持：'+', '.join(j['support']),'相反：'+', '.join(j['counter']),'走查：'+', '.join(j['walkIds']),'局限：'+j['unknown']]
        lines+=['','## 来源原文']
        lines += [f"- [{e['id']}] {e['source']} · {e['version']} · {e['excerpt']}" for e in r['evidence'] if e['id'] in r['refs']]
        lines+=['','## 走查快照']+[f"- [{w['id']}] {w['name']} {w['version']}：{w['result']}（{w.get('conditions','')}）" for w in r['walks']]
        lines+=['','## 局限',r['limit'],'','## 复核',r['note']]
        return PlainTextResponse('\n'.join(lines),media_type='text/markdown',headers={'Content-Disposition':f'attachment; filename="research-v{version}.md"'})
    return router


def check_due(path,config,client):
    """Called by the lifespan scheduler; compare whole-day schedules in UTC."""
    now=datetime.now(timezone.utc)
    for item in all_tasks(path):
        due=[]
        for m in item['monitors']:
            if m['paused'] or m['frequency']=='手动':continue
            last=datetime.fromisoformat(m['last_checked']) if m.get('last_checked') else None
            days=7 if m['frequency']=='每周' else 14
            if last is None or (now-last).total_seconds()>=days*86400:due.append(m['id'])
        if not due:continue
        with LOCK_GUARD:lock=LOCKS.setdefault((str(path),item['id']),threading.Lock())
        if not lock.acquire(blocking=False):continue
        try:
            t=read(path,item['id']); revision=t['revision']
            operate(t,'check',{'monitor_ids':due},config,client);save(path,t,revision)
        finally:lock.release()
