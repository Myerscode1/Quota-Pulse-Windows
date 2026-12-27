"""Workspace chart data and isolated native host message validation."""
import json
from queue import Queue
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock
from type_b import data, prefs, workspace_view as ui


class WorkspaceTests(TestCase):
    def setUp(self):
        d=data._quota({}, None, 'live', False, 'sample')
        d.update(plan_type='pro', weekly=50, weekly_reset=160000,weekly_present=True)
        self.app=SimpleNamespace(prefs=dict(prefs.DEFAULTS),data=d,tasks=[],connected=True,
            approval_pending=False,history={300:[],10080:[]},scope="private",tr=lambda a,b:a)

    def test_discontinuous_series(self):
        history=[(8400,(32,9000)),(8600,(30,9000)),(9020,(98,27000)),(15000,(92,27000))]
        result=ui.series(history,18000,18000,300)
        self.assertEqual(result["resets"],[9000])
        self.assertEqual([x for x,y in result["lines"] if y is None],[9020,15000])
        self.assertEqual(sum(x or 0 for x in result["drops"]),2)
        self.assertEqual(result["bars"][9],(8600,30,9000))
        self.assertIsNone(result["bars"][-1])

    def test_empty_is_not_zero(self):
        result=ui.series([],100000,604800,10080)
        self.assertFalse(result['lines'] or result['pace'])
        self.assertEqual(result['drops'],[None]*7)
        self.assertEqual(result['bars'],[None]*28)

    def test_windows_follow_actual_data(self):
        view=lambda:ui.snapshot(self.app,'drawer',100000)
        self.assertEqual([p['cycle'] for p in view()['periods']],[10080])
        self.app.data.update(five_hour=0,five_hour_reset=100050)
        self.assertEqual(view()['periods'][1]['value'],0)
        self.app.data['five_hour_reset']=99900
        self.assertIsNone(view()['periods'][1]['value'])
        self.app.history_cycle=10080
        self.assertEqual(ui.snapshot(self.app,'history',100000)['initialCycle'],10080)

    def test_task_bridge_hides_ids_and_rejects_stale_clicks(self):
        app=self.app
        app.jump=Mock()
        app.tasks=[dict(status='working',thread_id='secret-id',title='test')]
        w=ui.Workspace.__new__(ui.Workspace)
        w.__dict__.update(closed=False,app=app,page='tasks',process=True,scope=None,
            session=0,rev=0,ids=[],messages=Queue(),outgoing=Queue(),frame=Mock(),painted=True)
        w.update()
        state=w.outgoing.get_nowait()
        self.assertNotIn(b'secret-id',state)
        self.assertNotIn(b'private',state)
        msg=dict(action='workspace',dest='task',rev=json.loads(state)['rev'],index=0)
        for changes in [dict(index=False),dict(index=-1),dict(rev=0),dict(index=1)]:
            w.messages.put(dict(msg,**changes))
        w.tick()
        app.jump.assert_not_called()
        w.messages.put(msg)
        w.tick()
        app.jump.assert_called_once_with('secret-id')
        app.scope='other'
        w.update()
        w.messages.put(msg)
        w.tick()
        self.assertEqual(app.jump.call_count,1)

    def test_context_priority_and_stale_jump(self):
        app=self.app
        app.jump=Mock()
        app.contexts={"old-id":dict(at=1,margin=18000,title="lower"),
                      "current-id":dict(at=2,margin=9800,title="priority")}
        w=ui.Workspace.__new__(ui.Workspace)
        w.__dict__.update(closed=False,app=app,page='quick',process=True,scope=None,
            session=0,rev=0,ids=[],messages=Queue(),outgoing=Queue(),frame=Mock(),painted=True)
        w.update()
        raw=w.outgoing.get_nowait()
        self.assertNotIn(b'current-id',raw)
        state=json.loads(raw)
        self.assertEqual(state["nearCount"],2)
        self.assertEqual([c["title"] for c in state["contexts"]],["priority"])
        self.assertEqual(len(ui.snapshot(app,"tasks",100000)["contexts"]),2)
        msg=dict(action="workspace",dest="context",rev=state["rev"],index=0)
        w.messages.put(dict(msg,index=1))
        w.tick()
        app.jump.assert_not_called()
        w.messages.put(msg)
        w.tick()
        app.jump.assert_called_once_with("current-id")
        app.contexts["old-id"]["margin"]=3000
        w.messages.put(msg)
        w.tick()
        self.assertEqual(app.jump.call_count,1)

    def test_budget_used_does_not_stop_at_the_daily_target(self):
        self.app.data.update(weekly_reset=100000+5*86400, budget_start=[100000,60,100000+5*86400])
        for weekly, used, left in [(47,13,0), (48,12,0), (48.7,11.3,.7)]:
            self.app.data["weekly"]=weekly
            for page in ("quick","overview","history"):
                plan=ui.snapshot(self.app,page,100000)["budget"]
                self.assertEqual((plan["used"],plan["amount"],plan["left"]), (used,12,left))

    def test_monitor_and_quota_are_independent(self):
        app=self.app
        app.data["source"]="live"
        app.connected=False
        app.task_checked=99
        app.recheck_tasks=Mock()
        app.refresh=Mock()
        for state in ("checking","no_host","timeout","history"):
            app.monitor=state
            msg=ui.snapshot(app,"tasks",100000)
            self.assertEqual(msg["source"],"live")
            self.assertEqual(msg["monitor"],state)
            self.assertEqual(msg["checked"],99)
            self.assertTrue(msg["monitorText"])
        w=ui.Workspace.__new__(ui.Workspace)
        w.__dict__.update(closed=False,app=app,page="settings",process=True,
                          messages=Queue(),frame=Mock(),painted=True)
        for page in ("settings","analytics","tasks"):
            w.page=page
            w.messages.put(dict(action="workspace",dest="recheck"))
            w.tick()
        app.recheck_tasks.assert_called_once_with()
        app.refresh.assert_not_called()

    def test_offline_bundle(self):
        html=ui.document()
        self.assertIn("default-src 'none'",html)
        self.assertNotIn('<script src=',html)
        self.assertNotIn('showDemo',html)
        self.assertLess(len(html.encode()),2*1024*1024)

    def test_settings_messages_are_page_scoped_and_strictly_typed(self):
        app=self.app
        app.save=Mock()
        app.busy=False
        app.refresh=Mock()
        w=ui.Workspace.__new__(ui.Workspace)
        w.__dict__.update(closed=False,app=app,page='settings',process=True,
                          messages=Queue(),frame=Mock(),painted=True)
        state=ui.snapshot(app,'settings',100000)
        self.assertEqual(set(state["settings"]),set(ui.CHOICES))
        self.assertNotIn("daily_amounts",state["settings"])
        def send(key,value):
            w.messages.put(dict(action='workspace',dest='preference',key=key,value=value))
        for pair in [('focus',1),('short_notice',True),('theme','invalid'),
                     ('language',None),('daily_amounts',{}),([],True)]:
            send(*pair)
        w.tick()
        app.save.assert_not_called()
        send('quiet',False)
        w.tick()
        app.save.assert_called_once_with(quiet=False)
        w.page='drawer'
        send('quiet',True)
        w.messages.put(dict(action='workspace',dest='refresh'))
        w.tick()
        app.save.assert_called_once_with(quiet=False)
        app.refresh.assert_called_once()
        app.busy=True
        w.messages.put(dict(action='workspace',dest='refresh'))
        w.tick()
        app.refresh.assert_called_once()

    def test_count_without_expiry_in_quick_and_overview(self):
        self.app.data.update(credits=2, expires=[])
        for page in ("quick", "overview"):
            state=ui.snapshot(self.app,page,100000)
            self.assertEqual(state["credits"],2)
            self.assertIsNone(state["expiry"])
        self.assertEqual(ui.snapshot(self.app,"quick",100000)["expires"],[])

    def test_collapse_skips_plots_and_retains_budget_and_markers(self):
        app=self.app
        app.expanded=False
        app.extra=356
        app.data.update(five_hour=35,five_hour_reset=109000,expires=[100200,99999,100100])
        state=ui.snapshot(app,'quick',100000)
        self.assertEqual([100100,100200],state['expires'])
        self.assertFalse(state['stacked'])
        self.assertEqual([{},{}],[p['ranges'] for p in state['periods']])
        self.assertEqual(state['periods'][1]['marker'],.5)
        app.expanded=True
        state=ui.snapshot(app,'quick',100000)
        self.assertEqual(len(state['periods'][1]['usage']['hours']['rows']),24)
        self.assertFalse(state['periods'][1]['ranges'])

    def test_consumption_excludes_resets_and_separates_long_gaps_from_zero(self):
        rows=[(90000,(83,96000)),(90200,(81,96000)),(95000,(78,96000)),
              (96100,(100,114000)),(98000,(100,114000))]
        result=ui.consumption.distribution(rows,100000,False)
        self.assertEqual((result['total'],result['unplaced'],result['seconds']),(2,3,2100))
        self.assertEqual(result['rows'][-1]['value'],0)
        self.assertIsNone(result['rows'][0]['value'])
        self.assertIsNone(ui.consumption.distribution([],100000,True)['total'])

    def test_consumption_local_midnight_and_split_coverage(self):
        from datetime import datetime
        midnight=datetime(2026,12,24).timestamp()
        readings=[(midnight+t,(v,midnight+7200)) for t,v in [(-600,88),(600,86),(1200,85)]]
        bins=ui.consumption.distribution(readings,midnight+1600,True)['rows']
        self.assertEqual(len(bins),7)
        self.assertEqual([r['seconds'] for r in bins[-2:]],[600,1200])
        self.assertEqual([r['value'] for r in bins[-2:]],[None,3])

    def test_history_contains_paired_accuracy_and_both_distributions(self):
        self.app.history[10080]=[(100000-300*i,(50+i,160000)) for i in reversed(range(32))]
        p=ui.snapshot(self.app,'history',100000)['periods'][0]
        self.assertEqual(set(p['usage']),{'days','hours'})
        self.assertGreater(p['score']['count'],0)
        self.assertAlmostEqual(p['score']['mae'],0)
        self.assertAlmostEqual(p['score']['reference'],6)
        self.assertFalse(ui.snapshot(self.app,'overview',100000)['periods'][0]['ranges'])

    def test_companion_setting_types_and_bounds(self):
        app=self.app
        app.save=Mock()
        w=ui.Workspace.__new__(ui.Workspace)
        w.__dict__.update(closed=False,app=app,page='companion',process=True,
                          messages=Queue(),frame=Mock(),painted=True)
        self.assertEqual(set(ui.snapshot(app,'companion',100000)['settings']),set(ui.BEHAVIOR))
        for key,val in [('theme','dark'),('sleep',1),('idle_minutes',0),('idle_minutes',121),
                        ('idle_minutes',True),('idle_minutes',10.0),('idle_minutes',120)]:
            w.messages.put(dict(action='workspace',dest='preference',key=key,value=val))
        w.tick()
        app.save.assert_called_once_with(idle_minutes=120)

    def test_slot_ignores_old_page_and_invalid_bounds(self):
        w=ui.Workspace.__new__(ui.Workspace)
        w.page='analytics'
        w.app=SimpleNamespace(usage=w)
        w.frame=Mock()
        for change in [dict(x=-1),dict(y=True),dict(w=2),dict(h=0),dict(page='companion'),
                       dict(w=.9),dict(x=float('nan'))]:
            w.layout_slot(dict(dict(page='analytics',x=.3,y=.1,w=.6,h=.8),**change))
        self.assertIsNone(w.slot)

    def test_lucian_original_styles_and_attribution_ship_with_ui(self):
        folder=ui.UI/'lucian'
        html=ui.document()
        for element in ('018','299','288','039','416','417','429','433','438'):
            source=(folder/'original'/f'lucian-{element}.html').read_text(encoding='utf8')
            port=(folder/f'{element}.jsx').read_text(encoding='utf8')
            self.assertIn(source.splitlines()[0],port.splitlines()[0])
            self.assertIn(source.split('<style>')[1].split('</style>')[0],html)
        self.assertNotIn("Design review checklist",html)
