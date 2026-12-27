import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from type_b import samples

from type_b.analytics import _reference_periods, _reset_between, _usage_bins
from type_b.forecast import forecast_text


def en(zh, english):
    return english


class ForecastTests(unittest.TestCase):
    def test_numeric_history_retention_dedup_and_expired_cycle(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(
                samples, "path", return_value=Path(folder)/"samples.sqlite"), patch.object(
                samples.time,"time",return_value=700000), patch.object(samples.account,"current_scope",return_value="A"):
            status = dict(scope="A",observed=699999,weekly=0, weekly_reset=800000,
                          five_hour=45, five_hour_reset=699998)
            samples.record(dict(status,observed=1))
            samples.record(status)
            samples.record(status)
            history = samples.history(lambda:{})
            samples.include_current(history,status)
            self.assertEqual(history,{300:[],10080:[(699999,(0,800000))]})

    def test_concurrent_reports_do_not_double_count(self):
        points = [(100,40,9000), (400,30,9000), (410,35,9001), (420,30,9000), (700,20,9000)]
        self.assertEqual(_usage_bins(points,0,800,1), {0:20})
        samples = [(t,(v,r)) for t,v,r in points]
        self.assertEqual(forecast_text(samples,700,en), '~10 min at recent pace')
        self.assertEqual(forecast_text(samples+[(705,(22,9000))],705,en), 'Too few samples')

    def test_linear_pace_and_reset_jitter(self):
        samples = [(100, (40, 9100)), (400, (30, 9101)), (700, (20, 9099))]
        self.assertEqual(forecast_text(samples, 700, en, reset=9102), '~10 min at recent pace')
        self.assertEqual(forecast_text(samples, 800, en), '~9 min at recent pace')
        points = [(t, v, r) for t, (v, r) in samples]
        self.assertIsNone(_reset_between(*points[:2]))
        self.assertEqual(len(list(_reference_periods(points, 100, 700, 18000))), 1)
        self.assertEqual(forecast_text(samples, 700, en, reset=9500), 'Awaiting cycle sample')

    def test_no_projection_across_discontinuity(self):
        for stamp, reading in [(4500, (15, 9000)), (700, (15, 12000)), (700, (60, 9000))]:
            samples = [(100, (40, 9000)), (400, (30, 9000)), (stamp, reading)]
            self.assertEqual(forecast_text(samples, stamp, en), 'Too few samples')

    def test_flat_stale_reset_and_zero(self):
        samples = [(t, (60, 4000)) for t in (100, 300, 500)]
        self.assertEqual(forecast_text(samples, 500, en), 'No recent usage')
        self.assertEqual(forecast_text(samples, 1500, en), 'Stale sample')
        self.assertEqual(forecast_text([(4000, (40, 4000))], 4000, en), 'Awaiting cycle sample')
        self.assertEqual(forecast_text([(300, (0, 4000))], 300, en), 'Quota exhausted')
        samples = [(100, (99, 1500)), (400, (98, 1501)), (700, (97, 1500))]
        self.assertEqual(forecast_text(samples, 700, en), 'Likely lasts until reset')

    def test_usage_preserves_observed_zero_and_skips_missing_intervals(self):
        points = [(100, 90, 9000), (200, 90, 9001), (1500, 85, 9000),
                  (2000, 84, 8999), (3000, 99, 15000), (7000, 40, 15000),
                  (8000, None, None), (8999, 30, 15000)]
        self.assertEqual(_usage_bins(points, 0, 9000, 9), {0: 0, 1: 5, 2: 1})
