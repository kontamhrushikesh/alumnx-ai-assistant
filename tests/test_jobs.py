"""Offline tests. All documents, links and server responses are synthetic."""
import json
import os
import unittest
from io import BytesIO
from unittest.mock import patch
from zipfile import ZipFile

from pypdf import PdfWriter
from pypdf.generic import DecodedStreamObject, DictionaryObject, NameObject

from backend import jobs

SAMPLE = (
    "SAMPLE, someone@example.test",
    "Python Developer",
    "3 years of work experience",
    "Python, FastAPI, SQL",
    "B.Tech",
)
PROFILE = {"roles": ["Python Developer"], "skills": ["Python", "FastAPI", "SQL"],
           "experienceYears": 3, "education": ["B.Tech"]}
OPENING = {
    "jobTitle": "Junior Python Developer",
    "jobLink": "https://example.test/jobs/123?ref=alumnx",
    "location": "Pune",
    "companyName": "Sample Co.",
    "requiredSkills": ["Python", "SQL", "FastAPI", "Docker"],
    "minExperience": 0,
    "education": "Engineering degree",
}


def make_pdf(lines):
    buf = BytesIO()
    writer = PdfWriter()
    page = writer.add_blank_page(600, 800)
    font = DictionaryObject({NameObject("/Type"): NameObject("/Font"),
                             NameObject("/Subtype"): NameObject("/Type1"),
                             NameObject("/BaseFont"): NameObject("/Helvetica")})
    page[NameObject("/Resources")] = DictionaryObject({
        NameObject("/Font"): DictionaryObject({NameObject("/F1"): font})})
    stream = DecodedStreamObject()
    ops = " ".join(f"({line}) Tj 0 -20 Td" for line in lines)
    stream.set_data(f"BT /F1 12 Tf 50 750 Td {ops} ET".encode())
    page[NameObject("/Contents")] = stream
    writer.write(buf)
    return buf.getvalue()


def make_docx(lines):
    buf = BytesIO()
    xml = "".join(f"<w:p><w:r><w:t>{line}</w:t></w:r></w:p>" for line in lines)
    with ZipFile(buf, "w") as archive:
        archive.writestr("word/document.xml",
                         '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
                         f"<w:body>{xml}</w:body></w:document>")
    return buf.getvalue()


class ResumeTests(unittest.TestCase):
    def test_same_pdf_and_docx_extract_same_private_profile(self):
        for data, filename in [(make_pdf(SAMPLE), "sample.PDF"), (make_docx(SAMPLE), "sample.docx")]:
            self.assertEqual(jobs.parse_resume(data, filename), PROFILE)

    def test_unique_months_and_boundaries(self):
        profile = jobs.parse_resume(make_docx([
            "Work Experience", "Jan 2020 - Jan 2022", "Jun 2021 - Jan 2023",
            "Education", "2012 - 2016", "JavaScript, Node.js, React.js, PostgreSQL",
        ]), "example.docx")
        self.assertEqual(profile["experienceYears"], 3)
        self.assertEqual(profile["skills"], ["JavaScript", "Node.js", "React", "PostgreSQL"])

    def test_invalid_files(self):
        for data, name in [(b"", "a.pdf"), (b"wrong", "a.pdf"), (make_docx(SAMPLE), "a.exe"),
                           (b"x" * 5_242_881, "a.pdf"), (make_pdf([]), "a.pdf"), (b"wrong", "a.docx")]:
            with self.subTest(name=name), self.assertRaises(ValueError):
                jobs.parse_resume(data, name)

    def test_months_in_both_document_types(self):
        for create, extension in [(make_docx, "docx"), (make_pdf, "pdf")]:
            data = create(["Python Developer", "Experience: 6 months", "B.Tech"])
            self.assertEqual(jobs.parse_resume(data, "sample." + extension)["experienceYears"], .5)


def stream(message, *, session=None, sse=False):
    if sse:
        raw = ': starting\n\ndata: \n\ndata: {"method":"progress"}\n\ndata: ' + json.dumps(message) + "\r\n\r\n"
    else:
        raw = json.dumps(message)
    response = BytesIO(raw.encode())
    response.headers = {"Content-Type": "text/event-stream" if sse else "application/json"}
    if session:
        response.headers["Mcp-Session-Id"] = session
    return response


@patch.dict(os.environ, {"ALUMNX_MCP_URL": "https://api.alumnx.com/mcp/synthetic-test-id"})
class JobsTests(unittest.TestCase):
    def run_portal(self, result, profile=None, location=""):
        with patch.object(jobs, "build_opener") as opener:
            transport = opener.return_value.open
            transport.side_effect = [
                stream({"id": 1, "result": {"protocolVersion": "2025-06-18"}}, session="fake-session"),
                stream({}),
                stream({"id": 3, "result": {"tools": [
                    {"name": "unrelated_tool", "inputSchema": {}},
                    {"name": jobs.KEYWORD, "inputSchema": {"properties": {"keyword": {"type": "string"}}}},
                    {"name": jobs.RESUME, "inputSchema": {"properties": {"resume_text": {"type": "string"}}}},
                ]}}, sse=True),
                stream({"id": 4, "result": result}),
            ]
            answer = jobs.search_jobs("Python", profile, location)
            requests = [call.args[0] for call in transport.call_args_list]
            messages = [json.loads(r.data) for r in requests]
            self.assertEqual([m["method"] for m in messages],
                             ["initialize", "notifications/initialized", "tools/list", "tools/call"])
            self.assertNotIn("id", messages[1])
            self.assertEqual(requests[-1].get_header("Mcp-session-id"), "fake-session")
            self.assertEqual(requests[-1].get_header("Mcp-protocol-version"), "2025-06-18")
            return answer, messages[-1]["params"]

    def test_profile_scoring_sorting_dedup_and_location(self):
        rows = [{**OPENING, "jobLink": "https://example.test/b", "minExperience": 6},
                OPENING, OPENING,
                {**OPENING, "jobLink": "https://example.test/c", "location": "London"}]
        result, call = self.run_portal({"structuredContent": {"jobs": rows}},
                                       {**PROFILE, "email": "private@example.test"}, "pune")
        self.assertEqual(call["name"], jobs.RESUME)
        self.assertIn("FastAPI", call["arguments"]["resume_text"])
        self.assertNotIn("private", str(call))
        self.assertEqual(result["status"], "ok")
        self.assertEqual([job["fitScore"] for job in result["jobs"]], [85, 60])
        self.assertEqual([job["score"] for job in result["jobs"]], [75, 75])
        self.assertEqual(result["jobs"][0]["gaps"], ["Docker"])
        self.assertEqual(result["jobs"][0]["url"], OPENING["jobLink"])

    def test_keyword_and_unsafe_links(self):
        rows = [OPENING, {**OPENING, "jobLink": "javascript:forbidden"}]
        result, call = self.run_portal({"content": [{"type": "text", "text": json.dumps(rows)}]})
        self.assertEqual(call, {"name": jobs.KEYWORD, "arguments": {"keyword": "Python"}})
        self.assertEqual(len(result["jobs"]), 1)
        self.assertIsNone(result["jobs"][0]["score"])

    def test_duplicate_at_second_location_and_wrapped_results(self):
        response = {"title": "Results", "jobs": [
            {**OPENING, "location": "Puneville"}, OPENING,
        ]}
        result, _ = self.run_portal({"structuredContent": response}, location="Pune")
        self.assertEqual([job["location"] for job in result["jobs"]], ["Pune"])
        result, _ = self.run_portal({"structuredContent": response}, location="New Delhi")
        self.assertEqual(result["status"], "empty")

    def test_months_and_fractional_years(self):
        rows = [{**OPENING, "minExperience": "6-12 months"},
                {**OPENING, "jobLink": "https://example.test/c", "minExperience": "1.5 years"}]
        result, _ = self.run_portal({"structuredContent": {"jobs": rows}},
                                    {**PROFILE, "experienceYears": .5})
        self.assertEqual([job["fitScore"] for job in result["jobs"]], [85, 60])
        self.assertEqual([job["score"] for job in result["jobs"]], [75, 75])

    def test_host_validation_and_secret_redaction(self):
        with patch.object(jobs, "build_opener") as opener:
            for url in ("https://example.test/mcp/synthetic", "http://api.alumnx.com/mcp/synthetic",
                        "https://api.alumnx.com@mcp.example.test/mcp/synthetic"):
                with patch.dict(os.environ, {"ALUMNX_MCP_URL": url}):
                    self.assertEqual(jobs.search_jobs("Python")["status"], "error")
            opener.assert_not_called()
        result, _ = self.run_portal({"structuredContent": {"jobs": [
            {**OPENING, "companyName": os.environ["ALUMNX_MCP_URL"]}]}})
        self.assertEqual(result["status"], "error")
        self.assertNotIn(os.environ["ALUMNX_MCP_URL"], str(result))

    def test_unavailable_empty_unreadable_and_failure_are_distinct(self):
        with patch.dict(os.environ, {"ALUMNX_MCP_URL": ""}):
            self.assertEqual(jobs.search_jobs("Python")["status"], "unconfigured")
        for payload, expected in [
            ({"structuredContent": {"jobs": []}}, "empty"),
            ({"content": [{"type": "text", "text": "No matching jobs."}]}, "empty"),
            ({"content": [{"type": "text", "text": "unknown format"}]}, "error"),
            ({"structuredContent": {"jobs": [{"title": "missing link"}]}}, "error"),
            ({"isError": True, "content": [{"type": "text", "text": "private"}]}, "error"),
        ]:
            with self.subTest(payload=payload):
                result, _ = self.run_portal(payload)
                self.assertEqual(result["status"], expected)
                self.assertEqual(result["jobs"], [])
                self.assertNotIn("private", str(result))

    def test_unapproved_calls_never_reach_transport(self):
        with patch.object(jobs, "build_opener") as opener:
            with self.assertRaises(ValueError):
                jobs._Portal(os.environ["ALUMNX_MCP_URL"]).search("unrelated_tool", "ignored", "")
            opener.return_value.open.assert_not_called()
            opener.return_value.open.side_effect = TimeoutError("synthetic-test-id")
            answer = jobs.search_jobs("Python")
            self.assertEqual(answer["status"], "error")
            self.assertNotIn("synthetic-test-id", str(answer))


if __name__ == "__main__":
    unittest.main()
