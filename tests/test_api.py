"""Offline end-to-end API tests with isolated cookies, SQLite and synthetic data."""
import os
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import httpx

from backend import jobs, model, store
from backend.main import app, requests_by_ip
from tests.test_jobs import OPENING, PROFILE, SAMPLE, make_docx, make_pdf
from tests.test_knowledge import SAMPLE as KB


class ChatApiTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        kb = Path(temp.name, "knowledge.txt")
        kb.write_text(KB, encoding="utf-8")
        env = patch.dict(os.environ, KB_PATH=str(kb), DATABASE_URL="", COOKIE_SECURE="", GEMINI_FDE_TALENT_HUNT_KEY="",
                         SQLITE_PATH=str(kb.with_suffix(".db")), GEMINI_API_KEY="", ALUMNX_MCP_URL="")
        env.start()
        self.addCleanup(env.stop)
        requests_by_ip.clear()
        store.initialize()
        self.client = self.browser()

    def browser(self):
        client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test",
                                   headers={"X-Alumnx": "chat"})
        self.addAsyncCleanup(client.aclose)
        return client

    async def ask(self, text, thread=None):
        response = await self.client.post("/api/chat", json={"text": text, "threadId": thread})
        response.raise_for_status()
        return response.json()

    async def test_returning_browser_ratings_and_deletion(self):
        first = await self.ask("What programs does Alumnx offer?")
        tid = first["id"]
        mid = first["messages"][1]["id"]
        base = f"/api/threads/{tid}/messages/{mid}"
        self.assertEqual((await self.client.put(base + "/feedback", json={"feedback": "happy"})).status_code, 204)
        self.assertEqual((await self.client.put(base + "/saved", json={"saved": True})).status_code, 204)
        new = self.browser()
        self.assertEqual((await new.get("/api/state")).json()["threads"], [])
        self.assertEqual((await new.delete("/api/threads/" + tid)).status_code, 404)
        self.assertEqual((await new.put(base + "/feedback", json={"feedback": "neutral"})).status_code, 404)
        new.cookies.update(self.client.cookies)
        self.client = new
        second = await self.ask("How much is the second one?", tid)
        self.assertIn("₹321", second["messages"][-1]["text"])
        self.assertEqual(second["messages"][1]["feedback"], "happy")
        self.assertTrue(second["messages"][1]["saved"])
        self.assertEqual((await new.delete("/api/threads/" + tid)).status_code, 204)
        self.assertEqual((await new.get("/api/state")).json()["threads"], [])

    async def test_resume_to_matching_without_persisting_raw_contact(self):
        for ext, make in [("docx", make_docx), ("pdf", make_pdf)]:
            with self.subTest(ext=ext), patch.object(jobs._Portal, "search") as search, \
                    patch.dict(os.environ, ALUMNX_MCP_URL="https://api.alumnx.com/mcp/test-only"):
                search.return_value = {"structuredContent": {"jobs": [OPENING]}}
                response = await self.client.post("/api/resume?match=true&extension=" + ext,
                                                  content=make(SAMPLE))
                response.raise_for_status()
                bot = response.json()["messages"][-1]
                self.assertEqual(bot["profile"], PROFILE)
                self.assertEqual(bot["jobs"][0]["fitScore"], 85)
                self.assertEqual(bot["jobs"][0]["url"], OPENING["jobLink"])
                self.assertEqual(search.call_args.args[0], jobs.RESUME)
                self.assertNotIn("someone@", str(search.call_args))
                self.assertNotIn("someone@", (await self.client.get("/api/state")).text)

    async def test_search_requires_explicit_profile_or_requested_role(self):
        with patch.object(jobs, "search_jobs", return_value={"jobs": [], "status": "empty", "message": "None"}) as search:
            answer = await self.ask("Find Python jobs for me in Pune")
            search.assert_called_once_with("Python", None, "Pune")
            await self.ask("Only remote", answer["id"])
            search.assert_called_with("Python", None, "remote")
            search.reset_mock()
            self.assertTrue((await self.ask("Find jobs matching my résumé"))["messages"][-1]["needsResume"])
            prompt = await self.ask("Find jobs")
            await self.ask("Thanks!", prompt["id"])
            await self.ask("Find jobs for someone@example.test")
            search.assert_not_called()

    async def test_file_and_cross_site_validation(self):
        url = "/api/resume?extension=pdf"
        self.assertEqual((await self.client.post(url, content=b"bad format")).status_code, 400)
        self.assertEqual((await self.client.post(url, content=b"0" * 5242881)).status_code, 413)
        self.assertEqual((await self.client.post("/api/chat", json={"text": "Hello"},
                                                 headers={"Sec-Fetch-Site": "cross-site"})).status_code, 403)
        state = await self.client.get("/api/state")
        self.assertEqual(state.headers["cache-control"], "no-store")
        self.assertEqual(state.json()["threads"], [])

    async def test_missing_model_is_distinct_from_failed_call(self):
        offline = (await self.ask("Hello"))["messages"][-1]
        self.assertEqual(offline["sentimentSource"], "Local classifier")
        self.assertEqual(sum(s["cost"] for s in offline["stages"]), 0)
        with patch.dict(os.environ, GEMINI_API_KEY="synthetic", GEMINI_MODEL=model.DEFAULT_MODEL), \
                patch.object(model.httpx, "post") as mock:
            mock.return_value.json.return_value = []
            degraded = (await self.ask("Hello"))["messages"][-1]
            self.assertTrue(degraded["modelUnavailable"])
            self.assertIsNone(degraded["stages"][-2]["cost"])
            self.assertEqual(degraded["sentimentSource"], "Local classifier")
            mock.return_value.json.return_value = {
                "candidates": [{"content": {"parts": [{"text": "positive"}]}}],
                "usageMetadata": {"promptTokenCount": 1000, "candidatesTokenCount": 120,
                                  "thoughtsTokenCount": 5, "cachedContentTokenCount": 100}}
            with patch.dict(os.environ, GEMINI_INPUT_PER_MILLION="0.25", GEMINI_OUTPUT_PER_MILLION="1.50",
                            GEMINI_CACHED_PER_MILLION="0.025"):
                paid = (await self.ask("Thanks"))["messages"][-1]
            self.assertEqual(paid["sentimentSource"], "Gemini")
            self.assertEqual(paid["sentiment"], "positive")
            self.assertEqual(paid["stages"][-1]["output"], 125)
            self.assertAlmostEqual(paid["stages"][-1]["cost"], 0.000415)
        self.assertIsNone(model.usage("Test", model.DEFAULT_MODEL, {"promptTokenCount": "bad"})["cost"])
