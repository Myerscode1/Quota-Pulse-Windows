import unittest
from unittest.mock import patch

from type_b import exhaustion, forecast


def readings(*levels, deadline=18000):
    return [(150*i,(v,deadline)) for i,v in enumerate(levels)]


class ExhaustionTests(unittest.TestCase):
    def test_hit_only_once_without_future_samples(self):
        points = readings(20,15,10,5,0,0,0)
        seen = []
        project = forecast.projection
        def check(history, now, **kwargs):
            seen.append(list(history))
            return project(history, now, **kwargs)
        with patch.object(forecast,"projection",check):
            self.assertEqual(exhaustion.evaluate(points), exhaustion.Result(hits=1))
        self.assertEqual(seen, [points[:3]])

    def test_miss_abstention_and_false_alarm(self):
        self.assertEqual(exhaustion.evaluate(readings(75,74,73,0)).misses,1)
        self.assertEqual(exhaustion.evaluate(readings(75,74,74,0)).no_prediction,1)
        self.assertEqual(exhaustion.evaluate(readings(20,15,10,*([10]*12))).false_alarms,1)
        self.assertEqual(exhaustion.evaluate(readings(80,80,80,*([80]*12))).correct_negatives,1)

    def test_reset_gap_and_incomplete_windows_are_excluded(self):
        prefix = readings(20,15,10,deadline=900)
        for point, reason in [((900,(100,18900)), "natural_resets"),
                              ((400,(100,18400)), "suspected_manual_resets"),
                              ((1300,(0,18000)), "gaps")]:
            result = exhaustion.evaluate(prefix+[point])
            self.assertEqual(getattr(result,reason),1)
            self.assertEqual(result.false_alarms+result.hits+result.misses,0)
        self.assertEqual(exhaustion.evaluate(prefix),exhaustion.Result(unfinished=1))

    def test_full_quota_deadline_slide_is_not_manual(self):
        points = [(t,(100,t+18000)) for t in range(0,2101,150)]
        result = exhaustion.evaluate(points)
        self.assertEqual(result.suspected_manual_resets,0)
        self.assertEqual(result.correct_negatives,1)
