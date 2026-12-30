"""No live model or network requests. Sample dates, names and fees are fictional."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from backend import knowledge as kb
from scripts.import_kb import import_document


SAMPLE = """1.  About Alumnx AI Labs
Example company for retrieval tests.
Contact
Email
fictional@example.test
2.  About Fictional Person
Founder and CEO of the sample company.
3.  Our programs and curriculum
Program
Who it is for
Fee (per participant)
AI FDE Accelerator (Standard)
New builders
₹123
(₹120 plus taxes)
AI FDE Accelerator with Placement Support
Mock interviews
₹321
Personalised AI Mentorship
Senior learners
₹789
3.1  AI FDE Accelerator
This example program requires programming experience.
7 May to 14 May 2032
1 week
3 to 4 PM
online
How the week works
When
What happens
Saturdays
Sample project
Curriculum, week by week
Weekly project and Saturday
Week 1
Demo systems
Testing
What you will be able to do
Example
The two plans
Standard (₹123)
With Placement Support (₹321)
Coaching
No
Yes
An honest note on jobs
This example does not guarantee jobs.
3.2  Personalised AI Mentorship
One-on-one support for senior learners.
What is included
Priority support for 5 months.
Who it is for
Leaders.
6.  FDE Talent Hunt
A solo competition for future engineers.
solo challenge
1 Dec 2031
hunt starts
Prizes
7. Results
Winners announced by 7 Dec 2031.
Deliverables
"""


def prior(answer):
    return json.loads(json.dumps(dict(role="assistant", **answer)))


class KnowledgeTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name, "knowledge.txt")
        env = patch.dict(os.environ, KB_PATH=str(self.path))
        env.start()
        self.addCleanup(env.stop)
        self.addCleanup(kb._read.cache_clear)

    def install(self, text=SAMPLE):
        self.path.write_text(text, encoding="utf-8-sig")
        self.assertTrue(kb.kb_available())

    def test_guide_independent_of_missing_kb(self):
        for prompt, fragment in zip(kb.HUNT_PROMPTS + ["Who can participate in the Talent Hunt?"],
                                    ["23:59:59 IST", "out of 100", "GitHub", "individual"]):
            reply = kb.answer(prompt, [])
            self.assertIn(fragment, reply["text"])
            self.assertEqual(reply["category"], "Talent Hunt")
            self.assertIn("participant guide", reply["sources"][0]["title"])
        self.assertFalse(kb.kb_available())
        reply = kb.answer("What programs does Alumnx offer?", [prior(reply)])
        self.assertIn("isn't connected", reply["text"])
        self.assertFalse(reply["sources"])

    def test_schedule_and_prices_follow_imported_file(self):
        self.install()
        offers = kb.answer("What programs does Alumnx offer?", [])
        self.assertEqual(len(offers["sources"]), 3)
        self.assertIn("₹789", offers["text"])
        self.assertTrue(all(s["url"] == kb.KB_URL for s in offers["sources"]))
        price = kb.answer("How much does the AI FDE Accelerator cost?", [])
        self.assertIn("₹123", price["text"])
        self.assertIn("₹321", price["text"])
        self.assertNotIn("₹789", price["text"])
        self.assertIn("1 week", kb.answer("How long is it?", [prior(price)])["text"])
        comparison = kb.answer("What is the difference between the two plans?", [])
        self.assertIn("With Placement Support only", comparison["text"])
        self.assertIn("Coaching", comparison["text"])
        self.assertIn("7 May", kb.answer("When is the next cohort?", [])["text"])
        self.assertIn("Fictional Person", kb.answer("Who founded Alumnx?", [])["text"])
        self.assertIn("fictional@example.test", kb.answer("How do I contact Alumnx?", [])["text"])
        self.assertIn("programming", kb.answer("Tell me about the AI FDE Accelerator", [])["text"])

    def test_ordinals_and_reopened_history(self):
        self.install()
        history = [prior(kb.answer("What programs does Alumnx offer?", []))]
        second = kb.answer("How much is the second one?", history)
        self.assertIn("₹321", second["text"])
        self.assertNotIn("₹123", second["text"])
        self.assertIn("1 week", kb.answer("How long is the second one?", history)["text"])
        self.assertIn("does not specify", kb.answer("How long is the third one?", history)["text"])
        history.append(prior(kb.answer("What are the Accelerator fees?", [])))
        self.assertIn("Which item", kb.answer("How long is the second one?", history)["text"])

    def test_unverified_details(self):
        self.install()
        for prompt in ("What is the refund policy?", "What is the next cohort deadline?", "Who founded Examplecorp?",
                       "What is the price of an underwater photography course?",
                       "How much does the AI FDE Accelerator scholarship cover?"):
            reply = kb.answer(prompt, [])
            self.assertIn("couldn't find", reply["text"])
            self.assertEqual(reply["sources"], [])

    def test_conflicting_dates_are_attributed(self):
        self.install()
        for prompt in ("When does the Talent Hunt start?", "When are the Talent Hunt results?"):
            reply = kb.answer(prompt, [])
            self.assertEqual(len(reply["sources"]), 2)
            self.assertIn("2031", reply["text"])
            self.assertIn("Participant guide", reply["text"])

    def test_plain_text_courses_and_invalid_model_selection(self):
        self.install("Programs\nSample A\nPython basics.\nDuration: 4 days.\nSample B\nPython advanced.")
        result = kb.answer("What programs does Alumnx offer?", [], lambda *_: "invented answer")
        self.assertEqual([s["title"] for s in result["sources"]], ["Sample A", "Sample B"])
        self.assertNotIn("invented", result["text"])
        self.assertIn("couldn't find", kb.answer("How long is the second one?", [prior(result)])["text"])
        self.assertIn("4 days", kb.answer("How long is the first one?", [prior(result)])["text"])
        rejected = kb.answer("Which programs cover Python?", [], lambda *_: '{"ids":[]}')
        self.assertFalse(rejected["sources"])

    def test_failed_import_keeps_valid_document(self):
        self.install()
        bad = self.path.with_name("bad.txt")
        bad.write_text("<!doctype html>Sign in", encoding="utf-8")
        with self.assertRaises(ValueError):
            import_document(bad)
        self.assertEqual(self.path.read_text(encoding="utf-8-sig"), SAMPLE)


if __name__ == "__main__":
    unittest.main()
