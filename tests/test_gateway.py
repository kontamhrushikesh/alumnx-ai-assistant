"""Exercise the actual Google SDK with a local, synthetic HTTP transport."""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx

from backend import agent, budget, gateway, knowledge, model, store
from tests.test_knowledge import SAMPLE


class GatewayTests(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.key = "fictional-hunt-token"
        self.db = Path(tmp.name, "app.sqlite3")
        kb = Path(tmp.name, "kb.txt")
        kb.write_text(SAMPLE, encoding="utf-8")
        env = patch.dict(os.environ, GEMINI_FDE_TALENT_HUNT_KEY=self.key,
                         GEMINI_FDE_MODEL="", GEMINI_API_KEY="unused-direct-key",
                         DATABASE_URL="", SQLITE_PATH=str(self.db), KB_PATH=str(kb),
                         GEMINI_INPUT_PER_MILLION="", GEMINI_CACHED_PER_MILLION="",
                         GEMINI_OUTPUT_PER_MILLION="")
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(knowledge._read.cache_clear)
        store.initialize()
        self.calls = []
        self.status = 200
        self.message = "unavailable"
        self.balance = 0.55
        self.usage_status = 200
        mock = patch.object(httpx.HTTPTransport, "handle_request", self.respond)
        mock.start()
        self.addCleanup(mock.stop)

    def respond(self, request):
        self.calls.append(request)
        self.assertEqual(request.url.host, "fde-talent-hunt-geminikeys.onrender.com")
        if request.method == "GET":
            self.assertEqual(request.url.path, "/v1/usage")
            self.assertEqual(request.headers["authorization"], "Bearer " + self.key)
            return httpx.Response(self.usage_status, json={"user": "private@example.test",
                                  "remaining_usd": self.balance, "budget_usd": 0.55})
        self.assertEqual(request.headers["x-goog-api-key"], self.key)
        self.assertEqual(request.url.path, "/v1beta/models/gemini-3.5-flash-lite:generateContent")
        self.assertLessEqual(len(request.content), 200_000)
        self.assertLessEqual(json.loads(request.content)["generationConfig"]["maxOutputTokens"], 4096)
        if self.status != 200:
            return httpx.Response(self.status, json={"error": {"message": self.message, "code": self.status}})
        return httpx.Response(200, json={
            "candidates": [{"content": {"role": "model", "parts": [{"text": "positive"}]}}],
            "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 3, "thoughtsTokenCount": 2}
        })

    def test_sdk_routing_cost_privacy_and_cached_usage(self):
        previous = [{"role": "user", "text": "private@example.test"},
                    {"role": "assistant", "text": "sensitive summary", "profile": {"email": "hidden"}}]
        reply = agent.respond("Thanks, that was very helpful!", previous)
        self.assertEqual(reply["sentimentSource"], "Gemini", reply["stages"])
        self.assertEqual(reply["sentiment"], "positive")
        self.assertEqual(len(self.calls), 2)
        self.assertEqual(reply["stages"][-1]["output"], 5)
        self.assertAlmostEqual(reply["stages"][-1]["cost"], .0000425)
        content = self.calls[-1].content.decode()
        for raw in ("private@example.test", "sensitive summary", "Thanks,", "hidden", self.key):
            self.assertNotIn(raw, content)
        for _ in range(4):
            status = gateway.refresh()
            self.assertEqual(status["remainingUsd"], 0.55)
            self.assertNotIn("private", str(status))
        self.assertEqual(len(self.calls), 2)
        self.assertNotIn(self.key.encode(), self.db.read_bytes())

    def test_sensitive_turn_and_resume_stay_local(self):
        for question in ["My email is private@example.test. How much are the courses?",
                         "Can you help 9999999999?", "My private passphrase is secret"]:
            self.assertEqual(agent.respond(question, [])["sentimentSource"], "Local classifier")
        agent.respond("Review my résumé.", [], profile={"roles": [], "education": [], "skills": ["SQL"]})
        self.assertEqual(self.calls, [])

    def test_failures_no_retry_and_local_fallback(self):
        for code, detail, expected in [
            (401, "bad key", "auth"), (400, "Unknown model", "model"),
            (429, "requests per minute", "rate"), (429, "Monthly budget used up", "monthly"),
            (502, "busy", "upstream"), (400, "API key not valid", "auth"),
        ]:
            with self.subTest(code=code, detail=detail):
                self.key = f"synthetic-{expected}-{code}"
                os.environ["GEMINI_FDE_TALENT_HUNT_KEY"] = self.key
                self.calls.clear()
                self.status, self.message = code, detail
                reply = agent.respond("Thanks!", [])
                self.assertEqual(reply["gatewayReason"], expected)
                self.assertEqual(reply["sentimentSource"], "Local classifier")
                self.assertIsNone(reply["stages"][-2]["cost"])
                self.assertFalse(self.key in str(reply))
                self.assertEqual(agent.respond("Thanks!", [])["gatewayReason"], expected)
                self.assertEqual(len(self.calls), 2)

    def test_reject_unsupported_model_and_oversized_request(self):
        with patch.dict(os.environ, GEMINI_FDE_MODEL="not-a-supported-model"):
            self.assertEqual(agent.respond("Thanks!", [])["gatewayReason"], "model")
        self.assertEqual(self.calls, [])
        client = model.Model()
        self.assertIsNone(client.generate("Sentiment", "A" * 200001))
        self.assertEqual(client.reason, "size")
        self.assertEqual(self.calls, [])
        client = model.Model()
        # JSON serialization doubles these characters, exceeding the wire limit.
        self.assertIsNone(client.generate("Sentiment", "\\" * 110000))
        self.assertEqual(client.reason, "size")
        self.assertEqual([r.method for r in self.calls], ["GET"])

    def test_balance_cannot_cover_new_request(self):
        self.balance = 0.00001
        self.assertEqual(agent.respond("Thanks!", [])["gatewayReason"], "balance")
        self.assertEqual([r.method for r in self.calls], ["GET"])

    def test_usage_error_does_not_expose_details_or_submit_prompts(self):
        self.usage_status = 401
        self.assertEqual(agent.respond("Thanks!", [])["gatewayReason"], "auth")
        self.assertTrue(gateway.status()["syncError"])
        self.assertEqual([r.method for r in self.calls], ["GET"])

    def test_shared_minute_limit_and_monthly_reset(self):
        start = datetime(2026, 12, 31, 23, 58, tzinfo=timezone.utc).timestamp()
        with patch.object(budget.time, "time", return_value=start) as clock:
            with ThreadPoolExecutor(max_workers=8) as pool:
                results = list(pool.map(lambda _: budget.reserve(self.key), range(38)))
            self.assertEqual(results.count(None), 30)
            self.assertEqual(results.count("rate"), 8)
            clock.return_value = start + 60
            self.assertIsNone(budget.reserve(self.key))
            budget.fail(self.key, "monthly")
            budget.update_usage(self.key, .5)
            self.assertEqual(budget.reserve(self.key), "monthly")
            clock.return_value = start + 120
            self.assertIsNone(budget.status(self.key)["remainingUsd"])
            self.assertIsNone(budget.reserve(self.key))

    def test_concurrent_requests_reserve_funds_before_spending(self):
        budget.update_usage(self.key, .005)
        self.assertIsNone(budget.reserve(self.key, ticket="one", ceiling=.004))
        self.assertEqual(budget.reserve(self.key, ticket="two", ceiling=.004), "balance")
        budget.settle(self.key, "one", .0002)
        self.assertIsNone(budget.reserve(self.key, ticket="two", ceiling=.004))
