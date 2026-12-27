from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import patch

from type_b import analytics, backtest, quick


class InsightTests(TestCase):
    def setUp(self):
        self.app = SimpleNamespace(
            tr=lambda zh,en:en, prefs={},
            data=dict(five_hour=20, five_hour_reset=9100, weekly=56, weekly_reset=700+4*86400),
            history={300:[(100,(40,9100)),(400,(30,9100)),(700,(20,9100))],10080:[]})

    def test_single_source_and_no_future_inputs(self):
        before = quick.insight(self.app,"five_hour",700)
        self.assertEqual(before.pace,120)
        self.assertIn("May run out",before.risk)
        self.app.history[300].append((701,(99,18701)))
        self.assertEqual(before,quick.insight(self.app,"five_hour",700))
        self.assertEqual(before.text,quick.estimate(self.app,"five_hour",700))
        self.assertEqual(quick.insight(self.app,"weekly",700).daily,14)

    def test_no_stale_forecast_after_sleep(self):
        self.app.history[300].append((2400,(19,9100)))
        self.app.data["five_hour"] = 19
        result = quick.insight(self.app,"five_hour",2400)
        self.assertIsNone(result.pace)
        self.assertFalse(result.risk)

    def test_hidden_without_valid_weekly_limit(self):
        self.app.data.update(weekly=None,weekly_reset=None,weekly_unlimited=True)
        result = quick.insight(self.app,"weekly",700)
        self.assertEqual(analytics._forecast_rows(self.app,"weekly",700,result),[])
        self.assertIsNone(result.daily)

    def test_fallback_displays_actual_model_error(self):
        # Only one complete five-minute block despite two observed drops.
        self.app.history[300] = [(100,(40,9100)),(250,(30,9100)),(400,(20,9100))]
        with patch.object(backtest,"evaluate",return_value=backtest.Result(12,2.5,1.0,"robust")):
            result = quick.insight(self.app,"five_hour",400)
        self.assertEqual(result.report.model,"baseline")
        rows = analytics._forecast_rows(self.app,"five_hour",400,result)
        self.assertIn("2.50 pp",rows[-1])
