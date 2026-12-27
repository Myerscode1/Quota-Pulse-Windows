import unittest
from unittest.mock import patch

from type_b import backtest


class BacktestTests(unittest.TestCase):
    def setUp(self):
        backtest._evaluate.cache_clear()
        self.addCleanup(backtest._evaluate.cache_clear)

    def test_linear_real_models(self):
        points = [(300*i,(100-i,20000)) for i in range(40)]
        result = backtest.evaluate(points)
        self.assertGreater(result.count, 0)
        self.assertAlmostEqual(result.baseline_mae, 0)
        self.assertAlmostEqual(result.robust_mae, 0)
        self.assertEqual(result.model, "baseline")

    def test_prefix_nearest_measurement_actual_duration_and_cache(self):
        points = [(0,(90,8000)),(300,(87,8000)),(600,(84,8000)),
                  (1500,(75,8000)),(2300,(69,8000)),(2450,(65.5,8000))]

        def rate(history, now, *, reset, model):
            self.assertEqual(tuple(history),tuple(points[:3]))
            self.assertEqual(now,600)
            return .01 if model == "robust" else .02

        with patch("type_b.forecast.rate",side_effect=rate) as model:
            report = backtest.evaluate(points)
            self.assertEqual(report,backtest.Result(1,18.5,0.0,unchanged_mae=18.5))
            self.assertEqual(backtest.evaluate(points.copy()),report)
            self.assertEqual(model.call_count,2)
            points[-1] = (2450,(64.5,8000))
            self.assertEqual(backtest.evaluate(points).robust_mae,1.0)

    def test_breaks_and_missing_samples(self):
        for middle in [(None,8000),(90,8000),(80,8300),(80,None)]:
            points = [(0,(90,8000)),(300,(87,8000)),(600,(84,8000)),
                      (1500,middle),(2400,(66,8000))]
            self.assertEqual(backtest.evaluate(points),backtest.Result())
        self.assertEqual(backtest.evaluate([]),backtest.Result())
        self.assertEqual(backtest.evaluate(points[:3]+[(2521,(65,8000))]),backtest.Result())

    def test_28_minute_idle_period_cannot_bridge_a_holdout(self):
        points = [(0,(90,8000)),(300,(87,8000)),(600,(84,8000)),
                  (720,(83,8000)),(2400,(66,8000))]
        with patch("type_b.forecast.rate",return_value=.01) as model:
            self.assertEqual(backtest.evaluate(points),backtest.Result())
            model.assert_not_called()

    def test_evidence_and_scoring_limits(self):
        def cycle(start):
            return [(start+300*i,(100-i,start+18000)) for i in range(60)]
        def rates(history, now, *, reset, model):
            return 0 if model=="baseline" else 1/300
        with patch("type_b.forecast.rate",side_effect=rates) as model:
            self.assertEqual(backtest.evaluate(cycle(0)).model,"baseline")
            both = cycle(0)+cycle(18000)
            self.assertEqual(backtest.evaluate(both).model,"robust")
            model.reset_mock()
            dense = [p for i in range(20) for p in cycle(18000*i)]
            self.assertEqual(backtest.evaluate(dense).count,backtest.MAX_PAIRS)
            self.assertLessEqual(model.call_count,2*backtest.MAX_ATTEMPTS)

    def test_only_shared_predictions_are_scored(self):
        with patch("type_b.forecast.rate",side_effect=[.001,None]):
            points = [(0,(90,8000)),(300,(87,8000)),(600,(84,8000)),
                      (1500,(75,8000)),(2400,(66,8000))]
            self.assertEqual(backtest.evaluate(points),backtest.Result())

    def test_dense_week_cannot_evict_previous_cycle(self):
        week = backtest.RETENTION
        previous = [(t,(90,week)) for t in range(week-86400,week,300)]
        # More raw samples than the cache cap and more than 48 valid windows.
        dense = [(t,(90,2*week)) for t in range(week,week+5*86400,20)]
        scored = []

        def rate(history, now, *, reset, model):
            self.assertEqual(history[-1][0],now)
            self.assertEqual(history[0][1][1],reset)
            if model == "robust":
                scored.append(reset)
                return 0
            return .001

        with patch("type_b.forecast.rate",side_effect=rate):
            report = backtest.evaluate(previous+dense)
            self.assertEqual(report.count,48)
            self.assertEqual(report.model,"robust")
            self.assertEqual(scored.count(week),24)
            self.assertEqual(scored.count(2*week),24)
            # Once all previous observations age out, no promotion is possible.
            later = dense+[(2*week-1,(90,2*week))]
            self.assertEqual(backtest.evaluate(previous+later).model,"baseline")

    def test_unscorable_old_cycle_does_not_force_promotion(self):
        week = backtest.RETENTION
        points = [(t,(90,week if t<week else 2*week))
                  for t in range(week-86400,week+2*86400,300)]
        def rate(history, now, *, reset, model):
            if reset == week:
                return None
            return 0 if model=="robust" else .001
        with patch("type_b.forecast.rate",side_effect=rate) as model:
            result = backtest.evaluate(points)
            self.assertEqual(result.count,48)
            self.assertEqual(result.model,"baseline")
            self.assertLessEqual(model.call_count,2*backtest.MAX_ATTEMPTS)
