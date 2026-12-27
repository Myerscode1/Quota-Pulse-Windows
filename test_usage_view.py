import io
import json
import threading
from queue import Queue
import os
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch
from datetime import datetime, timedelta

from type_b import account, budget, data, prefs, quota_service, usage_data, usage_view


class UsageTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime.now().replace(hour=12).timestamp()
        self.scope = 'current'
        self.status = dict(weekly=61, weekly_reset=self.now+450000, scope=self.scope,
                           observed=self.now, source='live', budget_start=[self.now,70,self.now+450000],
                           five_hour=34, five_hour_reset=self.now+7200)
        self.options = dict(prefs.DEFAULTS)

    def test_rpc_does_not_wait_for_pipe_or_slow_exit(self):
        release, closed, finished = (threading.Event() for _ in range(3))
        class Pipe(io.StringIO):
            def __next__(self):
                if self.tell() == len(self.getvalue()):
                    release.wait(3)
                return super().__next__()
            def close(self):
                super().close()
                closed.set()
        def wait(timeout=None):
            release.wait(3)
            finished.set()
        proc = SimpleNamespace(stdin=io.StringIO(), wait=wait, stdout=Pipe(
            '{"id":1,"result":{}}\n{"id":2,"result":{"ok":true}}\n'))
        result = Queue()
        with patch.object(data._meter.shutil,'which',return_value='codex.exe'), \
             patch.object(data._meter.subprocess,'Popen',return_value=proc):
            worker = threading.Thread(target=lambda: result.put(data._meter.read_usage()))
            worker.start()
            try:
                self.assertEqual(result.get(timeout=1), {'ok':True})
                self.assertTrue(closed.wait(1))
            finally:
                release.set()
                worker.join(2)
        self.assertTrue(finished.wait(1))

    def test_stats_cache_is_scoped_dated_and_independent(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.enterContext(patch.object(quota_service,'HOME',home))
        self.enterContext(patch.object(account,'login_state',return_value=(self.scope,1)))
        self.enterContext(patch('time.time',return_value=self.now))
        row = dict(startDate=budget.local_day(self.now),tokens=40)
        self.enterContext(patch.object(data._meter,'read_usage',return_value={'dailyUsageBuckets':[row]}))
        self.assertTrue(usage_data.collect(self.scope,'tokens'))
        self.assertEqual(usage_data.cached(self.scope,self.now)['tokens']['value'][row['startDate']],40)
        self.assertFalse(usage_data.cached('other',self.now))
        self.assertFalse(usage_data.cached(self.scope,self.now+601))
        self.assertFalse(usage_data.cached(self.scope,self.now-1))
        with patch.object(budget,'local_day',return_value='tomorrow'):
            self.assertFalse(usage_data.cached(self.scope,self.now))
        with patch.object(usage_data,'activity',return_value={k:[0]*168 for k in ('messages','plugins','tools')}):
            self.assertTrue(usage_data.collect(self.scope,'hoursLocal'))
        self.assertEqual(set(usage_data.cached(self.scope,self.now)),{'tokens','hoursLocal'})
        with patch.object(account,'login_state',side_effect=[(self.scope,1),(self.scope,2)]):
            self.assertIsNone(usage_data.collect(self.scope,'tokens'))
        (home/'usage-tokens.json').write_text('broken')
        self.assertEqual(set(usage_data.cached(self.scope,self.now)),{'hoursLocal'})

    def test_slow_stat_does_not_block_other_source_or_discard_cache(self):
        for slow, fast in (('tokens','hoursLocal'),('hoursLocal','tokens')):
            gate = threading.Event()
            view = usage_view.UsageView.__new__(usage_view.UsageView)
            view.app = SimpleNamespace(scope=self.scope, data=self.status, prefs=self.options)
            view.frame = SimpleNamespace(after=lambda *args: None)
            view.process = True
            view.closed = False
            view.scope = view.day = None
            view.session = 0
            view.next_check = float('inf')
            view.painted = True
            view.loading = set()
            view.messages,view.outgoing = Queue(),Queue()
            def packet(v):
                return dict(at=self.now,day=budget.local_day(self.now),scope=self.scope,value=v)
            def read(scope, source):
                if source == slow:
                    gate.wait(3)
                    raise OSError('temporary failure')
                return packet(42)
            with patch.object(account,'current_scope',return_value=self.scope), \
                    patch.object(usage_data,'cached',return_value={slow:packet(12)}), \
                    patch.object(usage_data,'collect',side_effect=read), \
                    patch.object(usage_data.quick,'estimate',return_value=''), \
                    patch('time.time',return_value=self.now):
                try:
                    view.update()
                    initial=json.loads(view.outgoing.get_nowait())
                    self.assertTrue(initial['sources'][slow]['cached'])
                    self.assertTrue(initial['sources'][fast]['loading'])
                    msg=view.messages.get(timeout=1)
                    self.assertEqual(msg['source'],fast)
                    view.messages.put(msg)
                    view.tick()
                    self.assertEqual(json.loads(view.outgoing.get_nowait())[fast],42)
                finally:
                    gate.set()
                view.messages.put(view.messages.get(timeout=1))
                view.tick()
                final=json.loads(view.outgoing.get_nowait())
                self.assertEqual((final[slow],final[fast]),(12,42))
                self.assertTrue(final['sources'][slow]['cached'])
                self.assertFalse(view.loading)

    def test_detect_by_duration_not_plan_or_order(self):
        for name in ['plus','pro','prolite',None]:
            with patch('time.time',return_value=self.now):
                for weekly in [True,False]:
                    short = dict(window_minutes=300,used_percent=66,resets_at=self.now+7200)
                    week = dict(window_minutes=10080,used_percent=39,resets_at=self.now+450000)
                    reply = dict(plan_type=name,secondary=short if weekly else week,
                                 primary=week if weekly else short)
                    status = data._quota(reply,None,'live',False)
                    self.assertEqual(usage_data.layout(status,self.now),'dual')
                    self.assertEqual(usage_data.layout(status,self.now+8000),'week')
                    self.assertEqual(usage_data.layout(status,self.now+500000),'none')
                    self.assertEqual(usage_data.layout(dict(status,weekly_unlimited=True),self.now),'short')

    def test_daily_optional_and_gaps(self):
        self.assertIsNone(usage_data.daily({}))
        row = dict(startDate="2025-01-01",tokens=0)
        self.assertEqual(usage_data.daily(dict(dailyUsageBuckets=[row])),{"2025-01-01":0})
        for rows in ([row,row],[dict(row,tokens=False)],[dict(row,tokens=-1)]):
            with self.assertRaises(ValueError):
                usage_data.daily(dict(dailyUsageBuckets=rows))

    def test_activity_scope_and_tags(self):
        home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        at = datetime.fromtimestamp(self.now)
        with sqlite3.connect(home/'state_5.sqlite') as db:
            db.execute('CREATE TABLE threads(id,creator_account_id,creator_user_id,model,thread_source)')
            db.executemany('INSERT INTO threads VALUES(?,?,?,?,?)',[
                ('a','here','me','m','cli'),('b','here','else','m','cli'),
                ('c','here','me','m','guardian_review'),('d','else','me','m','cli')])
        db.close()
        with sqlite3.connect(home/'thread_history_1.sqlite') as db:
            db.execute('CREATE TABLE thread_items(thread_id,item_id,item_type,created_at_ms,item_json)')
            db.executemany('INSERT INTO thread_items VALUES(?,?,?,?,?)',[
                (tid,uid,kind,int(self.now*1000),json.dumps(dict(pluginId=tag)))
                for tid in 'abcd' for uid,kind,tag in [('1','userMessage',None),('1','userMessage',None),
                     ('2','mcpToolCall','app'),('3','mcpToolCall',None)]])
        db.close()
        result=usage_data.activity(home,('here','me'),at)
        self.assertEqual([sum(v) for v in result.values()],[1,1,2])
        self.assertEqual(result['tools'][156],2)
        self.assertIsNone(usage_data.activity(home,('here','someone'),at))

    def test_commit_rechecks_identity_deadline_and_value(self):
        self.enterContext(patch.object(account,'current_scope',return_value=self.scope))
        self.enterContext(patch('time.time',return_value=self.now))
        self.enterContext(patch.object(quota_service,'read_status',return_value=self.status))
        self.enterContext(patch.object(prefs,'read',return_value=self.options))
        save=self.enterContext(patch.object(prefs,'save',side_effect=self.options.update))
        msg=dict(day=budget.local_day(self.now),cycle=self.status['weekly_reset'],period='week',target=55)
        for bad in [dict(target=70),dict(target=-1),dict(target=True),dict(target=50.09),
                    dict(day='yesterday'),dict(cycle=0),dict(period='other')]:
            self.assertFalse(usage_data.commit(self.scope,dict(msg,**bad)))
        self.assertFalse(usage_data.commit('previous',msg))
        self.status['source']='cache'
        self.assertFalse(usage_data.commit(self.scope,msg))
        self.status['source']='live'
        save.assert_not_called()
        self.assertTrue(usage_data.commit(self.scope,msg))
        self.assertEqual(budget.daily(self.status,self.options,self.now).target,55)
        short = dict(msg,cycle=self.status['five_hour_reset'],period='short',target=35)
        self.assertTrue(usage_data.commit(self.scope,short))
        self.assertEqual(budget.short_limit(self.options),35)
        self.assertEqual(budget.daily(self.status,self.options,self.now).target,55)
        self.assertTrue(usage_data.commit(self.scope,dict(msg,target=None)))
        self.assertFalse(budget.daily(self.status,self.options,self.now).manual)
        self.assertEqual(budget.short_limit(self.options),35)
        for period in (short,msg):
            notice = {k:v for k,v in period.items() if k!="target"}
            self.assertFalse(usage_data.commit(self.scope,dict(notice,enabled=1)))
            self.assertFalse(usage_data.commit(self.scope,dict(period,enabled=True)))
            self.assertFalse(usage_data.commit(self.scope,dict(notice,enabled=True,cycle=0)))
            self.assertTrue(usage_data.commit(self.scope,dict(notice,enabled=False)))
            self.assertFalse(self.options["short_notice" if period==short else "daily_notice"])
            self.assertEqual(budget.short_limit(self.options),35)
        for n in [0,101,1.5,None]:
            self.assertFalse(usage_data.commit(self.scope,dict(short,target=n)))

    def test_no_demo_or_identity_in_webview(self):
        with patch.object(usage_data.quick,'estimate',return_value='available'):
            report = usage_data.snapshot(SimpleNamespace(data=self.status,prefs=self.options),self.now,{})
        self.assertNotIn('scope', report)
        self.assertEqual(report['mode'],'dual')
        self.assertIsNone(report['tokens'])
        for text in ('__DATA__','__LOGO__','__PET__','__STYLE__','__SCRIPT__','sessionStorage','Plus 模拟','01:40'):
            self.assertNotIn(text,usage_view.document())
