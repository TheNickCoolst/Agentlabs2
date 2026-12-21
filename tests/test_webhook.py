import unittest
from types import SimpleNamespace

from agentlab.webhook import build_job_event, post_job_event


class WebhookTests(unittest.TestCase):
    def test_build_job_event(self):
        event = build_job_event({"id": 1, "kind": "run", "status": "done"},
                                status="finished", task_id="t", error="none")
        self.assertEqual(event["event"], "job_finished")
        self.assertEqual(event["job_id"], 1)
        self.assertEqual(event["status"], "finished")
        self.assertEqual(event["result_task_id"], "t")
        self.assertEqual(event["error"], "none")

    def test_empty_url(self):
        result = post_job_event("", {"id": 1})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "webhook url is empty")

    def test_invalid_scheme(self):
        result = post_job_event("ftp://example.com", {"id": 1})
        self.assertFalse(result["ok"])
        self.assertEqual(result["error"], "webhook url must use http:// or https://")

    def test_getcode_fallback(self):
        class Response:
            def getcode(self):
                return 204
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False

        def opener(request, timeout):
            return Response()

        result = post_job_event("http://example.com/hook", {"id": 1}, opener=opener)
        self.assertTrue(result["ok"])
        self.assertEqual(result["status"], 204)


if __name__ == "__main__":
    unittest.main()