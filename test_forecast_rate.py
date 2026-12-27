import unittest

from type_b.forecast import forecast_text, projection, rate


def series(*values):
    return [(300*i,(v,18000)) for i,v in enumerate(values)]


class RateTests(unittest.TestCase):
    def test_projection_is_the_source_for_text_and_rate(self):
        points = series(40,30,20)
        result = projection(points,700)
        self.assertEqual(result.exhaustion,1200)
        self.assertEqual(result.speed,rate(points,700))
        self.assertEqual(result.text(lambda zh,en:en),"~9 min at recent pace")
        for reading in [None,True,-5,"10",float("nan"),float("inf"),110]:
            invalid = projection(points+[(700,(reading,18000))],700)
            self.assertIsNone(invalid.speed)
            self.assertIsNone(invalid.exhaustion)

    def test_default_speed_is_original_endpoint_average(self):
        points = series(90,88,86,66,64)
        self.assertAlmostEqual(rate(points,1200),26/1200)
        self.assertAlmostEqual(rate(points,1200,model="robust"),2/300)

    def test_idle_and_sparse_burst(self):
        self.assertEqual(rate(series(90,88,86,86,86,86),1500,model="robust"),0)
        dense = [(0,(90,18000)), (300,(90,18000)), (590,(72,18000)), (600,(70,18000))]
        self.assertIsNone(rate(dense,600,model="robust"))

    def test_both_models_project_from_last_observation(self):
        for model in ("baseline","robust"):
            points = series(40,30,20)
            self.assertAlmostEqual(rate(points,700,model=model),10/300)
            self.assertEqual(forecast_text(points,700,lambda zh,en:en,model=model),
                             "~9 min at recent pace")
            self.assertIsNone(rate(points,700,reset=19000,model=model))
            self.assertIsNone(rate(points,1600,model=model))
            self.assertIsNone(rate(points+[(650,(80,24000))],650,model=model))

    def test_long_gap_and_missing_sample_restart(self):
        for tail in ([(1800,(40,18000))], [(650,(None,18000)),(700,(50,18000))]):
            self.assertIsNone(rate(series(80,70,60)+tail,tail[-1][0],model="robust"))
        with self.assertRaises(ValueError):
            rate([],0,model="unknown")
