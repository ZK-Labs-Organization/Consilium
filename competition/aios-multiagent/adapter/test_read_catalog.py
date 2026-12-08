import threading
from concurrent.futures import Future, ThreadPoolExecutor
from unittest import TestCase
from unittest.mock import patch

from adapter.client import AdapterConfig, AdapterError, ThreshCoreClient


class ReadCatalogTests(TestCase):
    def test_overlapping_calls_share_one_read_and_later_calls_fetch_again(self):
        client = ThreshCoreClient(AdapterConfig("http://localhost/award-log"), coalesce_read_catalog=True)
        entered, joined, release = threading.Event(), threading.Event(), threading.Event()
        result = [{"name": "DiskTool", "status": "online"}]

        class ObservedFuture(Future):
            def result(self, *args, **kwargs):
                joined.set()
                return super().result(*args, **kwargs)

        def fetch():
            entered.set()
            if not release.wait(5):
                raise TimeoutError("test did not release directory read")
            return result

        with patch("adapter.client.Future", ObservedFuture), patch.object(client, "list_tools", side_effect=fetch) as read:
            with ThreadPoolExecutor(max_workers=2) as pool:
                leader = pool.submit(client.read_catalog)
                try:
                    self.assertTrue(entered.wait(5))
                    follower = pool.submit(client.read_catalog)
                    self.assertTrue(joined.wait(5))
                finally:
                    release.set()
                leader.result(5)[0]["status"] = "offline"
                self.assertEqual(follower.result(5), result)
            self.assertEqual(read.call_count, 1)
            self.assertEqual(client.read_catalog(), result)
            self.assertEqual(read.call_count, 2)
            self.assertEqual(client.read_catalog_stats(), {"fetches": 2, "joined": 1})

    def test_catalog_failure_does_not_poison_the_next_read(self):
        client = ThreshCoreClient(AdapterConfig("http://localhost/award-log"), coalesce_read_catalog=True)
        with patch.object(client, "list_tools", side_effect=[AdapterError("unavailable"), []]):
            with self.assertRaisesRegex(AdapterError, "unavailable"):
                client.read_catalog()
            self.assertEqual(client.read_catalog(), [])

    def test_write_descriptor_always_reads_fresh_catalog(self):
        client = ThreshCoreClient(AdapterConfig("http://localhost/award-log"), coalesce_read_catalog=True)
        row = {"name": "DiskTool"}
        with patch.object(client, "list_tools", return_value=[row]) as read, patch.object(
                client, "read_catalog", side_effect=AssertionError("unexpected shared catalog")):
            self.assertEqual(client._descriptor("DiskTool"), row)
            self.assertEqual(read.call_count, 1)
