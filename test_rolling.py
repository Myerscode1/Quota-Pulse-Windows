from unittest import TestCase
from type_b import analytics, drawer, forecast


class RollingWindowTests(TestCase):
    def test_full_quota_deadline_moves_until_first_drop(self):
        points = [(0,100,17985),(70,100,18065),(140,97,18090)]
        self.assertTrue(all(forecast.comparable(a,b) for a,b in zip(points,points[1:])))
        self.assertEqual(analytics._usage_bins(points,0,150,1), {0:3})
        runs, markers = drawer._series([(t,(v,d)) for t,v,d in points],0,150)
        self.assertFalse(markers)
        self.assertEqual(len(runs),1)
        self.assertEqual(len(list(analytics._reference_periods(points,0,150,18000))),1)

    def test_actual_reset_and_non_full_reading_still_split(self):
        self.assertEqual(analytics._reset_between((0,100,18000),(18005,100,36005)),18000)
        self.assertEqual(analytics._reset_between((0,95,18000),(70,100,18070)),70)
        self.assertFalse(forecast.rolling_deadline((0,100,18000),(70,97,19000)))
