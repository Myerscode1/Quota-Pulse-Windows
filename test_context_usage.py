import json
import os
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from type_b import context_usage as ctx, pet_ui


def reading(used, stamp=1):
    return dict(at=stamp, used=used, capacity=258400, point=244800,
                margin=max(0,244800-used),left=round(100*(258400-used)/258400),title="Sample")


def event(used):
    info=dict(last_token_usage=dict(total_tokens=used), model_context_window=258400,
              total_token_usage=dict(total_tokens=892721667))
    return json.dumps(dict(timestamp="2026-12-21T12:00:00Z",type="event_msg",
                           payload=dict(type="token_count",info=info)),separators=(",",":"))+"\n"


class ContextTests(unittest.TestCase):
    def test_raw_window_and_config(self):
        self.assertEqual(ctx.compact_at(258400,{}),244800)
        self.assertEqual(ctx.compact_at(258400,{"model_auto_compact_token_limit":182000}),182000)
        self.assertEqual(ctx.compact_at(258400,{"model_post_turn_compact_threshold_percent":80}),206720)
        self.assertEqual(ctx.compact_at(475000,{}),450000)
        self.assertEqual(ctx.limit({"context_lead":True}),20000)

    def test_local_scope_tail_and_compaction(self):
        with TemporaryDirectory() as tmp, patch.dict(os.environ,CODEX_HOME=tmp), \
                patch.object(ctx.account,"login_state",return_value=("A","U")):
            home = Path(tmp)
            folder = home/"sessions"
            folder.mkdir()
            db = sqlite3.connect(home/"state_5.sqlite")
            db.execute("create table threads(id,rollout_path,title,updated_at,creator_account_id,creator_user_id,archived,thread_source,model)")
            for key,owner,source in (("a","A","agent_created_thread"),("b","B","user"),
                                     ("c","A","guardian_review"),("d","A","user")):
                f = (home if key=="d" else folder)/f"log-{key}.jsonl"
                f.write_text("x"*ctx.TAIL+"\n"+event(235000)+'{"type":',encoding="utf8")
                db.execute("insert into threads values(?,?,?,1,?,'U',0,?,'demo')",
                           (key,"\\\\?\\"+str(f),"Sample",owner,source))
            db.commit()
            db.close()
            reader = ctx.Reader()
            rows = reader.read()
            self.assertEqual(list(rows),["a"])
            self.assertEqual((rows["a"]["left"],rows["a"]["margin"]),(9,9800))
            with patch.object(ctx,"last_sample",side_effect=AssertionError):
                self.assertEqual(reader.read(),rows)
            f=folder/"log-a.jsonl"
            with f.open("a") as out:
                out.write('\n{"type":"compacted"}\n')
            self.assertEqual(reader.read(),{})
            with f.open("a") as out:
                out.write(event(81000))
            self.assertEqual(reader.read()["a"]["margin"],163800)

    def test_notify_once_per_thread_rearm_after_recovery(self):
        alerts=ctx.Alerts()
        alerts.started=2
        self.assertFalse(alerts.check({"old":reading(240000)},{}))
        self.assertFalse(alerts.check({"a":reading(224799,2)},{}))
        self.assertEqual(len(alerts.check({"a":reading(224800,3),"b":reading(235000,3)},{})),2)
        self.assertFalse(alerts.check({"a":reading(224799,4)},{}))
        self.assertFalse(alerts.check({"a":reading(230000,5)},{}))
        self.assertFalse(alerts.check({"a":reading(85000,6)},{}))
        self.assertEqual(len(alerts.check({"a":reading(235000,7)},{})),1)
        self.assertFalse(alerts.check({"c":reading(235000,7)},{"context_lead":0}))
        self.assertFalse(alerts.check({"d":reading(235000,7)},{"focus":True}))
        self.assertFalse(alerts.check({"e":reading(230000,7)},{"context_lead":10000}))

    def test_hover_quantifies_only_the_nearest_chat(self):
        rows=ctx.ranked({"a":reading(230000),"b":reading(235000),"c":reading(80000)}, {})
        self.assertEqual(list(rows),["b","a","c"])
        row=pet_ui.context_row(rows,{})
        self.assertEqual((row.label,row.reset),("上下文 2 条临近压缩","剩余 9%"))
        self.assertNotIn("Sample", repr(row))
        self.assertIsNone(pet_ui.context_row(ctx.ranked({"x":reading(80000)},{}),{}))
        self.assertIsNone(pet_ui.context_row({},{}))
        self.assertEqual(ctx.details(rows["b"]),("已用 235K / 258.4K · 余 23.4K","距预计压缩约 9.8K"))
