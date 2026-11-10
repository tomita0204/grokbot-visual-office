import copy
import http.client
import json
import sqlite3
import tempfile
import threading
import unittest
import uuid
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit
from server.collector import Collector
from server.config import ROOT, load_config
from server.http import OfficeServer
from server.state import FIXED


class Upstream(BaseHTTPRequestHandler):
    requests = []
    fail_bots = False
    missing = set()
    fail_plan = False
    invalid_main = False
    busy_names = set()
    def log_message(self, *args): pass
    def do_GET(self):
        type(self).requests.append(('GET', self.path))
        path = urlsplit(self.path).path
        stamp = int(datetime.now(timezone.utc).timestamp() * 1000)
        if path == '/api/bots':
            if self.fail_bots: return self.reply(500, {})
            bots = [{'id':x[2], 'mainThreadId':('invalid' if self.invalid_main and x[0] == 'aya' else str(uuid.uuid5(uuid.NAMESPACE_DNS,x[0]))), 'busy':x[0] in self.busy_names, 'activity':'idle', 'waitingForTeammates':False, 'tasks':[{'threadId':str(uuid.uuid5(uuid.NAMESPACE_DNS,x[0])), 'title':'テストスレッド', 'busy':x[0] in self.busy_names,'updatedAt':stamp}]} for x in FIXED if x[2] not in self.missing]
            return self.reply(200, {'bots':bots,'groups':[]})
        if path == '/api/usage': return self.reply(200, {'total':{'turns':0,'input':0,'output':0,'cachedInput':0}, 'groups':[]})
        if path == '/api/plan-usage' and self.fail_plan: return self.reply(500, {})
        if path == '/api/plan-usage': return self.reply(200, {'providers':[{'id':'opencodeGo','name':'OpenCode','plan':'Go','ok':True,'fiveHour':{'available':True,'usedPercent':12,'remainingPercent':88,'resetsAt':'2026-11-10T11:42:11.640Z'},'weekly':None,'extra':[{'label':'Monthly','usedPercent':40,'remainingPercent':60,'resetsAt':'2026-12-01T00:00:00.000Z'}]}]})
        if path.startswith('/api/threads/'): return self.reply(200, {'messages':[{'id':str(uuid.uuid4()), 'kind':'text', 'text':'架空の返信'}], 'hasMore':False})
        return self.reply(404, {})
    def do_POST(self):
        body = self.rfile.read(int(self.headers['Content-Length']))
        type(self).requests.append(('POST', self.path, json.loads(body)))
        self.reply(202, {'status':'working'})
    def reply(self, status, obj):
        raw = json.dumps(obj).encode(); self.send_response(status); self.send_header('Content-Type','application/json'); self.send_header('Content-Length',str(len(raw))); self.end_headers(); self.wfile.write(raw)


class OfficeTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory(dir=ROOT / 'tmp')
        path = Path(cls.temp.name)
        cls.db = path / 'ledger.db'
        with sqlite3.connect(cls.db) as db:
            db.executescript('''CREATE TABLE cases (id INTEGER, title TEXT, status TEXT, stage TEXT, owner TEXT, risk TEXT, due_at TEXT, updated_at TEXT);
            CREATE TABLE approvals (id INTEGER, case_id INTEGER, subject TEXT, requested_by TEXT, requested_at TEXT, state TEXT);
            CREATE TABLE case_events (id INTEGER, case_id INTEGER, event TEXT, actor TEXT, created_at TEXT);''')
        cls.upstream = ThreadingHTTPServer(('127.0.0.1',0), Upstream)
        threading.Thread(target=cls.upstream.serve_forever, daemon=True).start()
        cfg = load_config(); cfg = copy.deepcopy(cfg)
        cfg['upstream']['baseUrl'] = 'http://127.0.0.1:' + str(cls.upstream.server_port)
        cfg['state']['path'] = str(path / 'state.json'); cfg['ledger']['path'] = str(cls.db)
        cfg['public']['origin'] = 'http://office.test'
        cls.collector = Collector(cfg)
        assert cls.collector.cycle()
        cls.server = OfficeServer(('127.0.0.1',0), cls.collector, cfg)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.bot = FIXED[0][2]; cls.thread = cls.collector.state['agents'][0]['mainThreadId']

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown(); cls.server.server_close(); cls.upstream.shutdown(); cls.upstream.server_close(); cls.temp.cleanup()

    def request(self, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', self.server.server_port, timeout=3)
        conn.request(method,path,body=body,headers=headers or {})
        resp=conn.getresponse(); raw=resp.read(); result=(resp.status, dict(resp.getheaders()), raw); conn.close(); return result

    def test_collection_and_state_http(self):
        self.assertTrue(any(path == '/api/bots?messages=0' for method,path,*_ in Upstream.requests if method == 'GET'))
        status, headers, raw = self.request('GET', '/state/agents.json')
        self.assertEqual(status, 200); self.assertEqual(headers['Cache-Control'],'no-store')
        state=json.loads(raw); self.assertEqual(len(state['agents']),8); self.assertTrue(self.collector.path.exists())
        self.assertTrue(state['usage']['accounts'][0]['monthly']['available'])
        self.assertEqual(state['usage']['accounts'][0]['fiveHour']['resetsAt'], '2026-11-10T11:42:11Z')
        status, _, raw = self.request('GET','/')
        self.assertEqual(status,200); self.assertIn(b'office-csrf',raw)

    def test_allowed_history_and_rejection(self):
        path = '/api/office/chat/' + self.bot + '/messages?threadId=' + self.thread + '&limit=50'
        self.assertEqual(self.request('GET',path)[0], 200)
        self.assertEqual(self.request('GET',path.replace(self.thread,str(uuid.uuid4())))[0], 403)
        self.assertEqual(self.request('GET','/%2e%2e/server/ledger.py')[0],404)
        self.assertEqual(self.request('GET','/server/ledger.py')[0],404)

    def test_csrf_origin_and_mock_send(self):
        path = '/api/office/chat/' + self.bot + '/messages'
        body = json.dumps({'text':'架空の送信','threadId':self.thread,'sendId':str(uuid.uuid4())}).encode()
        headers={'Content-Type':'application/json','Origin':'http://office.test'}
        self.assertEqual(self.request('POST',path,body,headers)[0],403)
        headers.update({'Cookie':'office_session='+self.server.session,'X-Office-CSRF':self.server.csrf})
        bad=dict(headers,Origin='http://evil.test'); self.assertEqual(self.request('POST',path,body,bad)[0],403)
        self.assertEqual(self.request('POST',path,body,headers)[0],200)
        self.assertEqual(self.request('POST',path,body,headers)[0],409)
        self.assertTrue(any(row[0]=='POST' for row in Upstream.requests))

    def test_platform_failure_retains_previous_status(self):
        old = copy.deepcopy(self.collector.state['agents'])
        Upstream.fail_bots = True
        try:
            self.assertTrue(self.collector.cycle())
            self.assertEqual([a['status'] for a in old], [a['status'] for a in self.collector.state['agents']])
            self.assertFalse(self.collector.state['office']['sources']['platform']['ok'])
        finally: Upstream.fail_bots = False

    def test_fractional_times_from_ledger(self):
        now=datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.640Z')
        with sqlite3.connect(self.db) as db:
            db.execute('INSERT INTO cases VALUES (1,?,?,?,?,?,?,?)', ('架空案件','InProgress','development','担当',None,None,now))
        try:
            self.assertTrue(self.collector.cycle())
            agent=self.collector.state['agents'][4]
            self.assertEqual(agent['status'],'working')
            self.assertEqual(agent['tasks'][0]['updatedAt'],now.replace('.640Z','Z'))
        finally:
            with sqlite3.connect(self.db) as db: db.execute('DELETE FROM cases')

    def test_missing_twice_then_return(self):
        bot = FIXED[5][2]
        Upstream.missing = {bot}
        try:
            self.assertTrue(self.collector.cycle())
            self.assertNotEqual(self.collector.state['agents'][5]['status'], 'offline')
            self.assertTrue(self.collector.cycle())
            self.assertEqual(self.collector.state['agents'][5]['status'], 'offline')
            self.assertNotIn('tasks', self.collector.state['agents'][5])
            Upstream.missing = set()
            self.assertTrue(self.collector.cycle())
            self.assertEqual(self.collector.state['agents'][5]['status'], 'idle')
        finally: Upstream.missing = set()

    def test_approval_and_ledger_failure_keeps_data(self):
        now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%S.640Z')
        with sqlite3.connect(self.db) as db:
            db.execute('INSERT INTO cases VALUES (1,?,?,?,?,?,?,?)', ('架空案件','WaitingApproval','development','担当',None,None,now))
            db.execute('INSERT INTO approvals VALUES (?,?,?,?,?,?)', (1,1,'架空の承認','担当',now,'open'))
        old_path = self.collector.cfg['ledger']['path']
        try:
            self.assertTrue(self.collector.cycle())
            agent = self.collector.state['agents'][4]
            self.assertEqual(agent['status'], 'waiting_approval')
            self.assertEqual(agent['tasks'][0]['confirms'][0]['question'], '架空の承認')
            self.assertEqual(self.collector.summary['openApprovals'], 1)
            self.collector.cfg['ledger']['path'] = old_path + '.missing'
            self.assertTrue(self.collector.cycle())
            self.assertFalse(self.collector.state['office']['sources']['ledger']['ok'])
            self.assertEqual(self.collector.summary['openApprovals'], 1)
        finally:
            self.collector.cfg['ledger']['path'] = old_path
            with sqlite3.connect(self.db) as db: db.execute('DELETE FROM approvals'); db.execute('DELETE FROM cases')

    def test_size_bot_thread_and_rate_limits(self):
        path = '/api/office/chat/' + self.bot + '/messages'
        headers={'Content-Type':'application/json','Origin':'http://office.test','Cookie':'office_session='+self.server.session,'X-Office-CSRF':self.server.csrf}
        def body(text, thread=None): return json.dumps({'text':text,'threadId':thread or self.thread,'sendId':str(uuid.uuid4())}).encode()
        self.assertEqual(self.request('POST',path,body('x'*2001),headers)[0],413)
        self.assertEqual(self.request('POST',path,body('   '),headers)[0],400)
        self.assertEqual(self.request('POST',path,body('x',str(uuid.uuid4())),headers)[0],403)
        self.assertEqual(self.request('POST',path.replace(self.bot,str(uuid.uuid4())),body('x'),headers)[0],403)
        self.assertEqual(self.request('POST',path,b'x'*8193,headers)[0],413)
        self.server.rates.clear()
        statuses = [self.request('POST',path,body('x'),headers)[0] for _ in range(6)]
        self.assertEqual(statuses, [200]*5 + [429])
        self.server.rates.clear()

    def test_invalid_timestamp_not_used_for_deadline_or_stuck(self):
        with sqlite3.connect(self.db) as db:
            db.execute('INSERT INTO cases VALUES (1,?,?,?,?,?,?,?)', ('架空案件','Assigned','development','担当',None,'2020-01-01T00:00:00Z','invalid'))
        try:
            self.assertTrue(self.collector.cycle())
            agent=self.collector.state['agents'][4]
            self.assertNotIn('updatedAt',agent['tasks'][0])
            self.assertNotEqual(agent['status'],'stuck')
            self.assertNotEqual(agent['tasks'][0].get('label'),'期限超過')
        finally:
            with sqlite3.connect(self.db) as db: db.execute('DELETE FROM cases')

    def test_security_headers_and_invalid_queries(self):
        status, headers, _ = self.request('GET','/')
        self.assertEqual(status,200)
        self.assertIn("frame-ancestors 'none'",headers['Content-Security-Policy'])
        self.assertEqual(headers['X-Content-Type-Options'],'nosniff')
        self.assertEqual(headers['X-Frame-Options'],'DENY')
        self.assertNotIn('Access-Control-Allow-Origin',headers)
        self.assertIn('SameSite=Strict',headers['Set-Cookie'])
        path = '/api/office/chat/' + self.bot + '/messages?threadId=' + self.thread
        self.assertEqual(self.request('GET',path+'&before=wrong')[0],400)
        self.assertEqual(self.request('GET',path+'&limit=51')[0],400)
        self.assertEqual(self.request('GET','/api/bots')[0],404)

    def test_logs_exclude_message_and_query(self):
        path='/api/office/chat/'+self.bot+'/messages'
        message='機密を模した架空文字列'
        payload=json.dumps({'text':message,'threadId':self.thread,'sendId':str(uuid.uuid4())}).encode()
        headers={'Content-Type':'application/json','Origin':'http://office.test','Cookie':'office_session='+self.server.session,'X-Office-CSRF':self.server.csrf}
        self.server.rates.clear()
        with self.assertLogs(level='INFO') as logs:
            self.assertEqual(self.request('POST',path+'?private=FAKE_SECRET',payload,headers)[0],200)
        combined=' '.join(logs.output)
        self.assertNotIn(message,combined)
        self.assertNotIn('FAKE_SECRET',combined)
        self.assertNotIn(self.server.session,combined)
        self.assertNotIn(self.server.csrf,combined)
        self.server.rates.clear()

    def test_platform_failure_keeps_status_but_refreshes_ledger(self):
        now = datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ')
        self.assertTrue(self.collector.cycle())
        old_status = self.collector.state['agents'][4]['status']
        with sqlite3.connect(self.db) as db:
            db.execute('INSERT INTO cases VALUES (1,?,?,?,?,?,?,?)', ('更新された架空案件','InProgress','development','担当',None,None,now))
        Upstream.fail_bots = True
        try:
            self.assertTrue(self.collector.cycle())
            agent = self.collector.state['agents'][4]
            self.assertEqual(agent['status'],old_status)
            self.assertEqual(agent['tasks'][0]['title'],'更新された架空案件')
        finally:
            Upstream.fail_bots = False
            with sqlite3.connect(self.db) as db: db.execute('DELETE FROM cases')

    def test_initial_platform_failure_does_not_create_state(self):
        cfg=copy.deepcopy(self.collector.cfg)
        cfg['state']['path'] = str(Path(self.temp.name) / 'never-written.json')
        instance=Collector(cfg); Upstream.fail_bots=True
        try:
            self.assertFalse(instance.cycle())
            self.assertFalse(instance.path.exists())
        finally: Upstream.fail_bots=False

    def test_usage_failure_retains_numbers_marks_old(self):
        self.collector.usage_due = 0
        Upstream.fail_plan = False
        self.assertTrue(self.collector.cycle())
        before=copy.deepcopy(self.collector.state['usage']['accounts'])
        old_at=self.collector.state['usage']['accountsAt']
        self.collector.usage_due = 0
        Upstream.fail_plan=True
        try:
            self.assertTrue(self.collector.cycle())
            usage=self.collector.state['usage']
            self.assertFalse(usage['accountsOk']); self.assertEqual(usage['accounts'],before); self.assertEqual(usage['accountsAt'],old_at)
        finally: Upstream.fail_plan=False

    def test_invalid_state_does_not_replace_last_file(self):
        self.assertTrue(self.collector.cycle())
        before=self.collector.path.read_bytes()
        Upstream.invalid_main=True
        try:
            self.assertFalse(self.collector.cycle())
            self.assertEqual(self.collector.path.read_bytes(), before)
        finally: Upstream.invalid_main=False

    def test_both_sources_fail_preserves_existing_data(self):
        self.assertTrue(self.collector.cycle())
        before=copy.deepcopy(self.collector.state['agents'])
        old_path=self.collector.cfg['ledger']['path']; self.collector.cfg['ledger']['path']=old_path+'.missing'
        Upstream.fail_bots=True
        try:
            self.assertTrue(self.collector.cycle())
            self.assertEqual(self.collector.state['agents'],before)
            self.assertFalse(self.collector.state['office']['sources']['platform']['ok'])
            self.assertFalse(self.collector.state['office']['sources']['ledger']['ok'])
        finally:
            Upstream.fail_bots=False; self.collector.cfg['ledger']['path']=old_path

    def test_done_result_and_backlog_state_mapping(self):
        from datetime import timedelta
        now=datetime.now(timezone.utc)
        stamp=lambda dt: dt.strftime('%Y-%m-%dT%H:%M:%S.123Z')
        with sqlite3.connect(self.db) as db:
            db.execute('INSERT INTO cases VALUES (1,?,?,?,?,?,?,?)', ('架空完了','Done','closed','担当',None,None,stamp(now)))
            db.execute('INSERT INTO cases VALUES (2,?,?,?,?,?,?,?)', ('提出済み架空案件','InProgress','development','担当',None,None,stamp(now)))
            db.execute('INSERT INTO cases VALUES (3,?,?,?,?,?,?,?)', ('対象外のバックログ','Backlog','development','担当',None,None,stamp(now)))
            db.execute('INSERT INTO case_events VALUES (1,1,?,?,?)', ('RESULT','ゆうき@開発',stamp(now)))
            db.execute('INSERT INTO case_events VALUES (2,2,?,?,?)', ('RESULT','ゆうき@開発',stamp(now)))
        try:
            self.assertTrue(self.collector.cycle())
            agent=self.collector.state['agents'][4]
            self.assertEqual(agent['status'],'done')
            self.assertEqual(agent['label'],'案件完了')
            by_id={x['id']:x for x in agent['tasks']}
            self.assertEqual(by_id['2']['label'],'提出済み・受理待ち')
            self.assertNotIn('3',by_id)
            with sqlite3.connect(self.db) as db:
                db.execute('UPDATE cases SET updated_at=? WHERE id=1',(stamp(now-timedelta(minutes=31)),))
            self.assertTrue(self.collector.cycle())
            agent=self.collector.state['agents'][4]
            self.assertEqual(agent['status'],'working')
            self.assertEqual(next(t for t in agent['tasks'] if t['id']=='2')['label'],'提出済み・受理待ち')
        finally:
            with sqlite3.connect(self.db) as db: db.execute('DELETE FROM case_events'); db.execute('DELETE FROM cases')

    def test_command_line_process_serves_mock_state(self):
        import socket
        import subprocess
        import sys
        import time
        cfg=copy.deepcopy(self.collector.cfg)
        cfg['state']['path']=str(Path(self.temp.name)/'cli-state.json')
        with socket.socket() as sock:
            sock.bind(('127.0.0.1',0)); port=sock.getsockname()[1]
        cfg['listen']['port']=port
        config_path=Path(self.temp.name)/'cli-config.json'
        config_path.write_text(json.dumps(cfg),encoding='utf-8')
        proc=subprocess.Popen([sys.executable,'-m','server.main','--config',str(config_path)],cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
        try:
            deadline=time.monotonic()+8
            while True:
                try:
                    conn=http.client.HTTPConnection('127.0.0.1',port,timeout=1)
                    conn.request('GET','/state/agents.json'); resp=conn.getresponse(); data=resp.read(); conn.close()
                    if resp.status == 200: break
                except (OSError,TimeoutError): pass
                if proc.poll() is not None or time.monotonic() > deadline: self.fail('サーバーの起動またはモック収集が失敗')
                time.sleep(.1)
            self.assertEqual(len(json.loads(data)['agents']),8)
            for path in ('/','/styles.css','/src/main.js','/src/ui.js','/adapters/openmausbot.js','/layouts/default.json'):
                conn=http.client.HTTPConnection('127.0.0.1',port,timeout=2)
                conn.request('GET',path); response=conn.getresponse(); response.read(); conn.close()
                self.assertEqual(response.status,200,path)
        finally:
            proc.terminate()
            try: proc.wait(timeout=5)
            except subprocess.TimeoutExpired: proc.kill(); proc.wait(timeout=5)

    def test_priority_outside_five_updates_state_and_includes_case(self):
        from datetime import timedelta
        self.assertTrue(self.collector.cycle())
        before=self.collector.path.read_bytes()
        now=datetime.now(timezone.utc)
        with sqlite3.connect(self.db) as db:
            for case_id in range(1,7):
                changed=(now-timedelta(minutes=case_id)).strftime('%Y-%m-%dT%H:%M:%SZ')
                status='Blocked' if case_id == 6 else 'InProgress'
                db.execute('INSERT INTO cases VALUES (?,?,?,?,?,?,?,?)',(case_id,'架空案件',status,'development','担当',None,None,changed))
        Upstream.busy_names = {'yuki'}
        try:
            self.assertTrue(self.collector.cycle())
            self.assertNotEqual(self.collector.path.read_bytes(),before)
            agent=self.collector.state['agents'][4]
            self.assertEqual(agent['status'],'stuck')
            self.assertEqual(agent['caseId'],'6')
            self.assertEqual(agent['currentTask'],'架空案件')
            self.assertEqual(len(agent['tasks']),5)
            self.assertIn('6',[task['id'] for task in agent['tasks']])
        finally:
            Upstream.busy_names = set()
            with sqlite3.connect(self.db) as db: db.execute('DELETE FROM cases')

    def test_more_than_five_priority_cases_use_priority_and_recency(self):
        from datetime import timedelta
        now=datetime.now(timezone.utc)
        with sqlite3.connect(self.db) as db:
            for case_id in range(1,9):
                changed=(now-timedelta(minutes=case_id)).strftime('%Y-%m-%dT%H:%M:%SZ')
                status='Blocked' if case_id in (6,8) else 'Done' if case_id in (1,2,3,4) else 'InProgress'
                stage='closed' if status == 'Done' else 'development'
                db.execute('INSERT INTO cases VALUES (?,?,?,?,?,?,?,?)',(case_id,'架空案件'+str(case_id),status,stage,'担当',None,None,changed))
                if status == 'Done':
                    db.execute('INSERT INTO case_events VALUES (?,?,?,?,?)',(case_id,case_id,'RESULT','ゆうき@開発',changed))
                if case_id in (5,7):
                    db.execute('INSERT INTO approvals VALUES (?,?,?,?,?,?)',(case_id,case_id,'架空質問','担当',changed,'open'))
        try:
            self.assertTrue(self.collector.cycle())
            agent=self.collector.state['agents'][4]
            self.assertEqual(agent['status'],'stuck')
            self.assertEqual(agent['caseId'],'6')
            self.assertEqual([task['id'] for task in agent['tasks']],['1','5','6','7','8'])
            self.assertEqual(sum(task['status'] == 'done' for task in agent['tasks']),1)
            self.assertEqual({task['id'] for task in agent['tasks'] if task.get('confirms')},{'5','7'})
        finally:
            with sqlite3.connect(self.db) as db:
                db.execute('DELETE FROM approvals'); db.execute('DELETE FROM case_events'); db.execute('DELETE FROM cases')

    def test_approval_and_done_outside_top_five_are_included(self):
        from datetime import timedelta
        now=datetime.now(timezone.utc)
        for priority in ('approval','done'):
            with self.subTest(priority=priority):
                with sqlite3.connect(self.db) as db:
                    for case_id in range(1,7):
                        changed=(now-timedelta(minutes=case_id)).strftime('%Y-%m-%dT%H:%M:%SZ')
                        is_done=case_id == 6 and priority == 'done'
                        db.execute('INSERT INTO cases VALUES (?,?,?,?,?,?,?,?)',(case_id,'架空案件'+str(case_id),'Done' if is_done else 'InProgress','closed' if is_done else 'development','担当',None,None,changed))
                        if is_done: db.execute('INSERT INTO case_events VALUES (?,?,?,?,?)',(case_id,case_id,'RESULT','ゆうき@開発',changed))
                        if case_id == 6 and priority == 'approval': db.execute('INSERT INTO approvals VALUES (?,?,?,?,?,?)',(1,6,'架空質問','担当',changed,'open'))
                try:
                    self.assertTrue(self.collector.cycle())
                    agent=self.collector.state['agents'][4]
                    self.assertEqual(agent['status'],'done' if priority == 'done' else 'waiting_approval')
                    self.assertEqual(agent['caseId'],'6')
                    task=next(task for task in agent['tasks'] if task['id'] == '6')
                    if priority == 'done': self.assertEqual(task['status'],'done')
                    else: self.assertEqual(task['confirms'][0]['question'],'架空質問')
                finally:
                    with sqlite3.connect(self.db) as db:
                        db.execute('DELETE FROM approvals'); db.execute('DELETE FROM case_events'); db.execute('DELETE FROM cases')

    def test_done_priority_respects_three_case_cap(self):
        from datetime import timedelta
        now=datetime.now(timezone.utc)
        with sqlite3.connect(self.db) as db:
            for case_id in range(1,9):
                changed=(now-timedelta(minutes=case_id)).strftime('%Y-%m-%dT%H:%M:%SZ')
                done=case_id <= 6
                db.execute('INSERT INTO cases VALUES (?,?,?,?,?,?,?,?)',(case_id,'架空案件'+str(case_id),'Done' if done else 'InProgress','closed' if done else 'development','担当',None,None,changed))
                if done: db.execute('INSERT INTO case_events VALUES (?,?,?,?,?)',(case_id,case_id,'RESULT','ゆうき@開発',changed))
        try:
            self.assertTrue(self.collector.cycle())
            agent=self.collector.state['agents'][4]
            self.assertEqual(agent['status'],'done')
            self.assertEqual(agent['caseId'],'1')
            self.assertEqual([task['id'] for task in agent['tasks']],['1','2','3','7','8'])
            self.assertEqual(sum(task['status'] == 'done' for task in agent['tasks']),3)
        finally:
            with sqlite3.connect(self.db) as db: db.execute('DELETE FROM case_events'); db.execute('DELETE FROM cases')

    def test_done_priority_uses_fractional_timestamp_at_boundary(self):
        from unittest.mock import patch
        now = datetime(2026,11,10,12,0,0,700000,tzinfo=timezone.utc)
        with sqlite3.connect(self.db) as db:
            db.execute('INSERT INTO cases VALUES (?,?,?,?,?,?,?,?)',(1,'架空完了','Done','closed','担当',None,None,'2026-11-10T11:30:00.800Z'))
            db.execute('INSERT INTO case_events VALUES (?,?,?,?,?)',(1,1,'RESULT','ゆうき@開発','2026-11-10T11:30:00.800Z'))
        try:
            with patch('server.collector.now_utc', return_value=now):
                self.assertTrue(self.collector.cycle())
            agent=self.collector.state['agents'][4]
            self.assertEqual(agent['status'],'done')
            self.assertEqual(agent['tasks'][0]['updatedAt'],'2026-11-10T11:30:00Z')
        finally:
            with sqlite3.connect(self.db) as db: db.execute('DELETE FROM case_events'); db.execute('DELETE FROM cases')
