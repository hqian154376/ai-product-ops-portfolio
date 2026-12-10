import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient
from insights import workbench as wb, workbench_tools as net, catalog, analysis
from insights.app import create_app

BRIEF=dict(title='连续创作研究',question='生成到编辑是否需要重复上传？',users='设计师',job='生成图片再修改墙面',goal='明确衔接机制')
TEXT='The editor preserves the current canvas and allows the user to continue editing without uploading again.'
PUBLIC=[(2,1,6,'',('93.184.216.34',443))]


class WorkbenchTests(unittest.TestCase):
    def setUp(self):
        self.path=Path(self.enterContext(tempfile.TemporaryDirectory()))/'test.db'
        self.client=self.enterContext(TestClient(create_app(self.path,{}),base_url='http://localhost'))
        self.enterContext(patch('insights.workbench_tools.socket.getaddrinfo',return_value=PUBLIC))
        r=self.client.post('/api/workbench/tasks',json=BRIEF)
        self.assertEqual(r.status_code,201,r.text)
        self.t=r.json()

    def act(self,action,data=None,code=200):
        response=self.client.post(f"/api/workbench/tasks/{self.t['id']}/{action}",json={'revision':self.t['revision'],'data':data or {}})
        self.assertEqual(response.status_code,code,response.text)
        if code==200:self.t=response.json()
        return response

    def prepared(self):
        self.act('add_product',{'name':'Tool A','kind':'直接竞品','url':'https://docs.example/a','fit':'同一任务'})
        self.act('add_product',{'name':'Tool B','kind':'替代方案','url':'https://docs.example/b','fit':'另一种方式'})
        self.act('confirm_scope')
        with patch('insights.workbench.net.fetch_source',return_value={'title':'Docs','url':'https://docs.example/a','body':TEXT,'digest':'v1','published':None}):self.act('collect')
        for e in self.t['evidence'][:]:self.act('approve',{'id':e['id']})

    def model(self,bad=False,counter=False):
        def run(config,client,instruction,task,schemas,dispatch,**kwargs):
            rows=dispatch('find_evidence',{})
            dispatch('open_evidence',{'ids':[r['id'] for r in rows]})
            walks=dispatch('read_walks',{})
            refs=[r['id'] for r in rows]
            return dict(finding='当前资料显示可能延续画布，操作适用范围仍需验证。',suggestion='比较底图延续机制。',limit='不推断总体用户收益。',judgments=[dict(id='J01',title='上下文机制',answer='材料描述了画布延续。',support=['FAKE'] if bad else refs,counter=[],walkIds=[w['id'] for w in walks],unknown='版本与权限待核实',status='资料分析')]),[]
        return patch('insights.workbench.net.model_run',side_effect=run)

    def test_persistence_and_revision_conflict(self):
        before=self.t['revision'];self.act('brief',{'minutes':45})
        self.assertEqual(wb.read(self.path,self.t['id'])['minutes'],45)
        r=self.client.post(f"/api/workbench/tasks/{self.t['id']}/brief",json={'revision':before,'data':{'minutes':90}})
        self.assertEqual(r.status_code,409)

    def test_original_excerpt_and_budget_guards(self):
        self.prepared()
        self.act('approve',{'id':self.t['evidence'][0]['id'],'excerpt':'This was invented and is not present in the source.'},422)
        self.act('plan');self.act('confirm_plan',{'selected':self.t['planSelection']})
        self.assertEqual(len(self.t['walks']),3)
        self.act('brief',{'minutes':45});self.act('confirm_scope');self.act('plan')
        choices=self.t['planChoices'];self.act('confirm_plan',{'selected':[p['id'] for p in choices]},422)

    def test_snapshots_and_exports_and_scope_changes(self):
        self.prepared();self.act('plan');self.act('confirm_plan',{'selected':self.t['planSelection']})
        w=self.t['walks'][0];self.act('walk',{'id':w['id'],'version':'v1','conditions':'same image','result':'Observed a repeated upload.'})
        with self.model():self.act('report')
        first=copy.deepcopy(self.t['reports'][0])
        self.act('walk',{'id':w['id'],'version':'v2','conditions':'same image','result':'No repeated upload in this version.'})
        self.assertEqual(self.t['reports'][0],first)
        with self.model():self.act('report')
        self.assertEqual(len(self.t['reports']),2)
        self.assertEqual(self.t['reports'][0],first)
        self.assertIn('Observed a repeated upload',self.client.get(f"/api/workbench/tasks/{self.t['id']}/reports/1/export").text)
        self.act('scope',{'selected':[self.t['pool'][0]['id']]})
        self.act('report',code=422)

    def test_invalid_model_citations_do_not_save_report(self):
        self.prepared();revision=self.t['revision']
        with self.model(bad=True):self.act('report',code=502)
        self.assertEqual(wb.read(self.path,self.t['id'])['revision'],revision)
        self.assertEqual(wb.read(self.path,self.t['id'])['reports'],[])

    def test_csv_roundtrip_and_collision_atomicity(self):
        self.prepared();csv=wb.export_csv(self.t,'evidence');size=len(self.t['evidence'])
        self.act('import_csv',{'csv':csv});self.assertEqual(len(self.t['evidence']),size)
        self.act('import_csv',{'csv':csv.replace(TEXT,'Some conflicting content that is long enough')},422)
        self.assertEqual(len(wb.read(self.path,self.t['id'])['evidence']),size)

    def test_collect_deduplicates_and_keeps_failed_sources(self):
        self.prepared();size=len(self.t['evidence'])
        with patch('insights.workbench.net.fetch_source',return_value={'title':'Docs','url':'https://docs.example/a','body':TEXT,'digest':'v1','published':None}):self.act('collect')
        self.assertEqual(len(self.t['evidence']),size)
        with patch('insights.workbench.net.fetch_source',side_effect=catalog.InputError('HTTP 403')):self.act('collect')
        self.assertEqual(len([e for e in self.t['evidence'] if e['status']=='failed']),2)

    def test_discovery_groups_official_sources_and_collects_each(self):
        results=[{'url':'https://krita.org/','title':'Krita','snippet':'Painting'},
                 {'url':'https://docs.krita.org/png','title':'PNG','snippet':'PNG docs'}]
        def model(config,client,instruction,task,schemas,dispatch,**kwargs):
            dispatch('search_web',{'query':'painting PNG tools'})
            candidates=[dict(name=name,url=row['url'],kind='直接竞品',summary='Painting',fit='PNG task',flow='Export',why='Test export')
                        for name,row in zip(('Krita','Krita manual'),results)]
            return dict(candidates=candidates,dimensions=[dict(key='export',label='Export',question='How?')],gaps=[]),[]
        with patch('insights.workbench.net.search_web',return_value=results),patch('insights.workbench.net.model_run',side_effect=model):self.act('discover')
        self.assertEqual(len(self.t['pool']),1)
        self.assertEqual(self.t['pool'][0]['sources'],[r['url'] for r in results])
        self.act('confirm_scope')
        def page(url):return dict(url=url,title='Docs',body=TEXT,digest=url)
        with patch('insights.workbench.net.fetch_source',side_effect=page) as fetch:self.act('collect')
        self.assertEqual(fetch.call_count,2)
        self.assertEqual(len(self.t['evidence']),2)

    def test_monitor_compares_same_source_and_detects_reverted_content(self):
        self.prepared()
        with self.model():self.act('report')
        self.act('monitor',{'version':1,'judgmentId':'J01','product':self.t['pool'][0]['id'],'title':'Canvas'})
        self.assertEqual(self.t['monitors'][0]['url'],'https://docs.example/a')
        for digest in ('v2','v1'):
            with patch('insights.workbench.net.fetch_source',return_value=dict(title='Docs',url='https://docs.example/a',body=TEXT,digest=digest)):self.act('check')
        self.assertEqual(len(self.t['events']),2)

    def test_monitor_update_retest_and_revision(self):
        self.prepared()
        with self.model():self.act('report')
        self.act('monitor',{'version':1,'judgmentId':'J01','product':self.t['pool'][0]['id'],'title':'Canvas','frequency':'每周'})
        with patch('insights.workbench.net.fetch_source',return_value={'title':'New docs','url':'https://docs.example/a','body':TEXT+' New version.','digest':'v2'}):self.act('check')
        event=self.t['events'][0]
        self.act('retest',{'id':event['id'],'version':'v2','conditions':'same image','result':'Now carries canvas forward'},422)
        self.act('approve',{'id':event['newEvidence']})
        self.act('retest',{'id':event['id'],'version':'v2','conditions':'same image','result':'Now carries canvas forward'})
        with self.model():self.act('report')
        self.assertEqual(self.t['events'][0]['resolvedVersion'],2)
        self.assertEqual(self.t['reports'][0]['version'],1)
        size=len(self.t['events'])
        with patch('insights.workbench.net.fetch_source',return_value={'title':'New docs','url':'https://docs.example/a','body':TEXT+' New version.','digest':'v2'}):self.act('check')
        self.assertEqual(len(self.t['events']),size)

    def test_private_url_and_origin_writes_blocked(self):
        with patch('insights.workbench_tools.socket.getaddrinfo',return_value=[(2,1,6,'',('127.0.0.1',443))]):
            with self.assertRaises(catalog.InputError):net.public_url('http://localhost/')
        for url in ('file:///etc/passwd','http://user:pass@example.com','http://example.com:8712/'):
            with self.assertRaises(catalog.InputError):net.public_url(url)
        r=self.client.post('/api/workbench/tasks',json=BRIEF,headers={'Origin':'https://elsewhere.invalid'})
        self.assertEqual(r.status_code,403)
