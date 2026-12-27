"""Weekly quota reporting and display-only overrides."""
from datetime import datetime, timezone
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from pet_visuals import quota_tooltip_text
from type_b import data, quick, samples


NOW = 1_800_000_000


class WeeklyQuotaTests(unittest.TestCase):
    def panel(self, weekly=None, *, manual=False, primary=True):
        snapshot = {}
        if primary:
            snapshot["primary"] = dict(window_minutes=300, used_percent=20, resets_at=NOW+600)
        if weekly is not None:
            snapshot["secondary"] = dict(window_minutes=10080, **weekly)
        with patch.object(data.time, "time", return_value=NOW):
            status = data._quota(snapshot, datetime.fromtimestamp(NOW, timezone.utc), "live", False)
        return SimpleNamespace(data=status, prefs={"unlimited_if_missing": manual},
                               history={}, tr=lambda zh, en: en)

    def check_non_numeric(self, app, estimate, *, explicit=False, manual=False):
        self.assertIsNone(app.data["weekly"])
        self.assertIs(app.data["weekly_unlimited"], explicit)
        self.assertIs(quick.unlimited(app, "weekly"), explicit or manual)
        self.assertFalse(quick.unlimited(app, "five_hour"))
        self.assertEqual(quick.estimate(app, "weekly", NOW), estimate)
        self.assertEqual([r[0] for r in samples.readings(app.data)], [300])
        for language in ("zh", "en"):
            week = quota_tooltip_text(app.data, NOW, language).splitlines()[1]
            self.assertEqual("∞" in week, explicit)
            self.assertNotIn("%", week)

    def test_explicit_unlimited(self):
        app = self.panel(dict(unlimited=True))
        self.assertTrue(app.data["weekly_present"])
        self.check_non_numeric(app, "No weekly cap", explicit=True)

    def test_missing_does_not_imply_unlimited(self):
        app = self.panel()
        self.assertFalse(app.data["weekly_present"])
        self.check_non_numeric(app, "Awaiting quota")

    def test_manual_display_needs_a_valid_short_window(self):
        self.check_non_numeric(self.panel(manual=True), "No weekly cap (manual)", manual=True)
        unavailable = self.panel(manual=True, primary=False)
        self.assertFalse(quick.unlimited(unavailable, "weekly"))
        self.assertEqual(list(samples.readings(unavailable.data)), [])

    def test_numeric_limit_takes_precedence_even_at_zero(self):
        for used in (0, 32, 100):
            with self.subTest(used=used):
                app = self.panel(dict(used_percent=used, resets_at=NOW+9000), manual=True)
                self.assertFalse(quick.unlimited(app, "weekly"))
                self.assertEqual(app.data["weekly"], 100-used)
                self.assertIn(f"{100-used}%", quota_tooltip_text(app.data, NOW).splitlines()[1])
                self.assertIn((10080, NOW, 100-used, NOW+9000), list(samples.readings(app.data)))
                self.assertNotIn("No weekly cap", quick.estimate(app, "weekly", NOW))

    def test_expired_or_incomplete_window_is_still_present(self):
        for weekly in (dict(used_percent=29, resets_at=NOW), {}, dict(unlimited="false")):
            with self.subTest(weekly=weekly):
                app = self.panel(weekly, manual=True)
                self.assertTrue(app.data["weekly_present"])
                self.check_non_numeric(app, "Awaiting quota")
