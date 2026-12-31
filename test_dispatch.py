import unittest
from datetime import date, timedelta

import numpy as np

from dispatch import Battery, best_pair, bid_prices, schedule, validate


class Dispatch(unittest.TestCase):
    def test_idle(self):
        for v in [-20.0, 0.0, 42.0]:
            self.assertAlmostEqual(schedule([v] * 24)["throughput_mwh"], 0)

    def test_unphysical_relaxation(self):
        b = Battery(cost=0)
        self.assertAlmostEqual(schedule([-90.0], b)["net_eur"], 0.0)
        plan = schedule([-90.0], b, relax=True)
        self.assertGreater(plan["net_eur"], 4.0)
        self.assertEqual(plan["overlap_hours"], 1)

    def test_audit(self):
        z = np.zeros(2)
        for c, d in [
            ([1.0, 0.0], [0.9025, 0.0]),
            ([0.0, 1.0], [0.0, 0.0]),
            ([0.0, 0.0], [2.0, 0.0]),
        ]:
            with self.assertRaises(ValueError):
                validate(z, Battery(), np.array(c), np.array(d))

    def test_both_orders(self):
        for p in [[100.0, 0.0], [0.0, 100.0]]:
            self.assertAlmostEqual(schedule(p)["net_eur"], best_pair(p))

    def test_cycle_cap(self):
        self.assertAlmostEqual(
            schedule([-90.0, 100.0] * 12, Battery(cycles=0))["net_eur"], 0.0
        )

    def test_generated_days(self):
        rng = np.random.default_rng(42)
        for n in (23, 24, 25):
            for _ in range(5):
                p = rng.normal(30, 60, n)
                plan = schedule(p)
                self.assertGreaterEqual(plan["net_eur"] + 1e-6, best_pair(p))
                self.assertEqual(plan["overlap_hours"], 0)
                self.assertAlmostEqual(plan["soc"][-1], 1.0)

    def test_forecast(self):
        day = date(2019, 10, 27)
        history = {day: np.zeros(24), day + timedelta(days=7): np.ones(24)}
        self.assertIsNone(bid_prices(day, [2, 2], history))
        history[day - timedelta(days=7)] = np.arange(24)
        np.testing.assert_array_equal(
            bid_prices(day, [1, 2, 2, 3], history), [1, 2, 2, 3]
        )

    def test_parameters(self):
        for p in ([], [np.nan], [np.inf], [[1]]):
            with self.assertRaises(ValueError):
                schedule(p)
        with self.assertRaises(ValueError):
            Battery(efficiency=1.1)
