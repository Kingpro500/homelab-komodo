import copy
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from node_version_notifications import notify, enqueue


def record():
    return {"node": "pc6", "execution_id": "123", "rows": [
        {"ct": "340", "apps": [{"name": "qdrant", "version": "1.0", "latest": "1.1",
         "status": "outdated", "image": "qdrant/qdrant:latest", "registry_checked": True}]}]}


class Notifications(unittest.TestCase):
    def test_new_changed_and_recovery_are_queued_but_identical_checks_are_not(self):
        sent = []
        def send(body):
            sent.append(body)
            return len(sent)
        with tempfile.TemporaryDirectory() as d:
            r = record()
            self.assertEqual(notify(r, d, send)["status"], "queued")
            r["execution_id"] = "124"
            self.assertEqual(notify(r, d, send)["status"], "unchanged")
            r["rows"][0]["apps"][0]["latest"] = "1.2"
            self.assertEqual(notify(r, d, send)["queue_row_id"], 2)
            r["rows"][0]["apps"] = []
            self.assertEqual(notify(r, d, send)["queue_row_id"], 3)
            self.assertEqual(notify(r, d, send)["status"], "unchanged")
        self.assertIn("CT340 qdrant", sent[0]["message"])
        self.assertEqual(sent[0]["kilde"], "node-version-check/pc6")

    def test_failed_enqueue_is_retried_and_keeps_previous_state(self):
        with tempfile.TemporaryDirectory() as d:
            r = record()
            notify(r, d, lambda body: 1)
            old = (Path(d) / "pc6-notifications.json").read_text()
            r["rows"][0]["apps"][0]["latest"] = "1.2"
            def fail(body):
                raise TimeoutError()
            with self.assertRaises(TimeoutError):
                notify(r, d, fail)
            self.assertEqual((Path(d) / "pc6-notifications.json").read_text(), old)
            self.assertEqual(notify(r, d, lambda body: 2)["status"], "queued")

    def test_same_tag_change_and_missing_registry_are_reported(self):
        with tempfile.TemporaryDirectory() as d:
            r = record()
            a = r["rows"][0]["apps"][0]
            a.update(status="current", image_update=True)
            sent = []
            self.assertEqual(notify(r, d, lambda body: sent.append(body) or 1)["findings"], 1)
            self.assertIn("endret image", sent[0]["message"])
            a.update(image_update=False, registry_checked=False)
            notify(r, d, lambda body: sent.append(body) or 2)
            self.assertIn("registry-kontroll uavklart", sent[-1]["message"])

    def test_queue_requires_a_matching_stored_row(self):
        from unittest.mock import MagicMock
        body = {"title": "Versjonsfunn pc6", "message": "test", "kilde": "node-version-check/pc6"}
        for result, accepted in [
            ([{"id": 7, **body}], True), ({"message": "Workflow was started"}, False),
            ([{"id": 8, **body, "kilde": "other"}], False)]:
            response = MagicMock()
            response.__enter__.return_value.read.return_value = json.dumps(result).encode()
            with patch("urllib.request.urlopen", return_value=response):
                if accepted:
                    self.assertEqual(enqueue(body), 7)
                else:
                    with self.assertRaises(RuntimeError):
                        enqueue(body)

if __name__ == "__main__":
    unittest.main()
