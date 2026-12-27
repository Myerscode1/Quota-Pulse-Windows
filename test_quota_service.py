from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import patch

from type_b import quota_service as service


class QuotaServiceTests(unittest.TestCase):
    def setUp(self):
        home = TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.enterContext(patch.object(service, "HOME", Path(home.name)))
        self.enterContext(patch.object(service, "POLL", .01))
        self.scope = self.enterContext(patch.object(service.account, "current_scope", return_value="A"))
        self.record = self.enterContext(patch.object(service.samples, "record"))
        self.live = dict(scope="A", observed=time.time(), five_hour=78, weekly=60,
                         source="live", error=False)
        self.load = self.enterContext(patch.object(service.data, "load_quota", return_value=self.live))

    def test_expiry_and_identity(self):
        def publish(**changes):
            service._write("quota-service.json", dict(status=dict(self.live, **changes)))
            return service.read_status()
        self.assertEqual(publish(), self.live)
        self.assertIsNone(publish(five_hour_reset=time.time()-1)["five_hour"])
        self.assertIsNone(publish(observed=time.time()-service.TTL))
        self.assertIsNone(publish(scope="B"))
        self.scope.return_value = None
        self.assertIsNone(publish(scope=None))
        self.assertTrue(service.refresh_finished(service.request_refresh()))

    def test_load_failure_keeps_only_current_account(self):
        self.load.side_effect = RuntimeError()
        cached = service._refresh("A", self.live)
        self.assertEqual(cached, dict(self.live, error=True, source="cache"))
        self.assertIsNone(service._refresh("B", self.live))

    def test_failed_refresh_after_expiry_publishes_no_old_numbers(self):
        self.load.side_effect = OSError("offline")
        expired = dict(self.live, observed=time.time()-service.TTL-1)
        service._write("quota-service.json", dict(status=expired))
        stop, received = Event(), []
        def capture(update):
            received.append(update)
            if len(received) == 2:
                stop.set()
        worker = service.start(stop, capture)
        try:
            self.assertTrue(stop.wait(2))
            self.assertEqual(received, [None, {"scope":"A", "error":True}])
            self.assertIsNone(service.read_status())
        finally:
            stop.set()
            worker.join(2)

    def test_one_worker_coalesces_requests_and_stops(self):
        stop, reading, release, published = Event(), Event(), Event(), Event()
        def load(live):
            reading.set()
            release.wait(3)
            return self.live
        def callback(value):
            if value:
                published.set()
            raise RuntimeError("consumer failure")
        self.load.side_effect = load
        first = service.request_refresh()
        worker = service.start(stop, callback)
        try:
            self.assertTrue(reading.wait(2))
            self.assertIs(service.start(stop), worker)
            second = service.request_refresh()
            self.assertFalse(service.refresh_finished(second))
            release.set()
            self.assertTrue(published.wait(2))
            self.assertTrue(service.refresh_finished(first))
            self.assertTrue(service.refresh_finished(second))
            self.assertEqual(service.read_status(), self.live)
        finally:
            stop.set()
            release.set()
            worker.join(2)
        self.assertFalse(worker.is_alive())
        self.record.assert_called_once_with(self.live)
        self.load.assert_called_once_with(live=True)

    def test_switched_during_query(self):
        stop, started, cleared, release, done = Event(), Event(), Event(), Event(), Event()
        def slow(live):
            started.set()
            release.wait(3)
            done.set()
            return self.live
        def publish(value):
            if value is None and started.is_set():
                cleared.set()
        self.load.side_effect = slow
        worker = service.start(stop, publish)
        try:
            self.assertTrue(started.wait(1))
            self.scope.return_value = "B"
            self.assertTrue(cleared.wait(1))
            stop.set()
            worker.join(.5)
            self.assertFalse(worker.is_alive())
            self.load.assert_called_once_with(live=True)
        finally:
            stop.set()
            release.set()
            done.wait(1)
        self.record.assert_not_called()
        self.assertFalse((service.HOME/"quota-service.json").exists())

    def test_database_failure_does_not_prevent_publication(self):
        self.record.side_effect = RuntimeError()
        stop, published = Event(), Event()
        worker = service.start(stop, lambda status: published.set() if status else None)
        try:
            self.assertTrue(published.wait(1))
            self.assertTrue(worker.is_alive())
            self.assertEqual(service.read_status(), self.live)
        finally:
            stop.set()
            worker.join(1)
