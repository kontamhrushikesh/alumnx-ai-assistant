"""Alumnx Jobs searches, portal response normalization and evidence-based ranking."""
from __future__ import annotations

import json
import ssl
import truststore
import os
import re
import time
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from .resume import DEGREES, SKILLS, parse_resume, recognize

__all__ = ["parse_resume", "search_jobs"]
KEYWORD = "search_jobs_by_keyword"
RESUME = "search_jobs_by_resume"
VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
MAX_REPLY = 2 * 1024 * 1024


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None  # Never forward the participant's URL or profile to a new host.


def _response(stream, request_id: int, deadline: float) -> dict:
    """Read one matching JSON-RPC response without waiting for an SSE stream to close."""
    if "text/event-stream" in stream.headers.get("Content-Type", "").lower():
        remaining, lines = MAX_REPLY, []
        while remaining > 0 and time.monotonic() < deadline:
            line = stream.readline(remaining + 1)
            remaining -= len(line)
            if remaining < 0:
                raise ValueError
            if line.startswith(b"data:"):
                lines.append(line[5:].strip())
            if not line.strip() and lines:
                event = b"\n".join(lines).strip()
                lines = []
                if event:
                    message = json.loads(event)
                    if message.get("id") == request_id and "method" not in message:
                        return message
            if not line:
                break
        raise ValueError
    data = stream.read(MAX_REPLY + 1)
    if len(data) > MAX_REPLY:
        raise ValueError
    return json.loads(data)


class _Portal:
    """Request-scoped MCP client with a two-tool allowlist and a bounded response size."""
    def __init__(self, endpoint: str):
        url = urlsplit(endpoint)
        if (url.scheme != "https" or url.hostname not in {"api.alumnx.com", "alumnx.com"}
                or url.username is not None or url.port not in (None, 443)
                or not url.path.startswith("/mcp/") or not url.path[5:].strip("/")):
            raise ValueError
        self.endpoint = endpoint
        self.opener = build_opener(_NoRedirect(), HTTPSHandler(context=truststore.SSLContext(ssl.PROTOCOL_TLS_CLIENT)))
        self.deadline = time.monotonic() + 24
        self.sequence = 0
        self.headers = {"Content-Type": "application/json", "Accept": "application/json, text/event-stream"}

    def _post(self, method: str, params: dict) -> dict:
        self.sequence += 1
        payload = {"jsonrpc": "2.0", "method": method, "params": params}
        if method != "notifications/initialized":
            payload["id"] = self.sequence
        request = Request(self.endpoint, json.dumps(payload).encode(), self.headers, method="POST")
        timeout = min(12, self.deadline - time.monotonic())
        if timeout <= 0:
            raise TimeoutError
        with self.opener.open(request, timeout=timeout) as stream:
            if "id" not in payload:
                return {}
            if method == "initialize" and (session := stream.headers.get("Mcp-Session-Id")):
                if not re.fullmatch(r"[!-~]{1,256}", session):
                    raise ValueError
                self.headers["Mcp-Session-Id"] = session
            response = _response(stream, self.sequence, self.deadline)
        if (response.get("id") != self.sequence or "error" in response
                or response.get("result", {}).get("isError")):
            raise ValueError
        return response["result"]

    def search(self, name: str, value: str, location: str) -> dict:
        if name not in (KEYWORD, RESUME):
            raise ValueError
        init = self._post("initialize", {
            "protocolVersion": VERSIONS[0],
            "clientInfo": {"name": "alumnx-chat", "version": "1.0"},
            "capabilities": {},
        })
        version = init["protocolVersion"]
        if version not in VERSIONS:
            raise ValueError
        self.headers["MCP-Protocol-Version"] = version
        self._post("notifications/initialized", {})
        page = {}
        for _ in range(5):
            listing = self._post("tools/list", page)
            for tool in listing["tools"]:
                if tool["name"] == name:
                    args = _search_arguments(tool["inputSchema"], name, value, location)
                    if "topN" in tool["inputSchema"].get("properties", {}):
                        args["topN"] = 30
                    return self._post("tools/call", {"name": name, "arguments": args})
            if not listing.get("nextCursor"):
                break
            page = {"cursor": listing["nextCursor"]}
        raise ValueError


def _search_arguments(schema: dict, name: str, value: str, location: str) -> dict:
    props = schema["properties"]
    aliases = (("resume", "resumetext", "resumecontent", "cv", "cvtext", "profile", "text", "query")
               if name == RESUME else ("keyword", "keywords", "query", "searchterm", "search", "role", "text"))
    keys = {key.lower().replace("_", ""): key for key in props}
    key = next((keys[alias] for alias in aliases if alias in keys), None)
    if not key:
        strings = [k for k, v in props.items() if v.get("type") == "string"
                   and k.lower() not in {"city", "location", "country", "url", "email"}]
        if len(strings) != 1:
            raise ValueError
        key = strings[0]
    args = {key: [value] if props[key].get("type") == "array" else value}
    for option in ("location", "city"):
        if option in props and location:
            args[option] = location
            break
    for option in schema.get("required", []):
        if option not in args:
            if option not in {"limit", "page", "page_size", "top_k", "max_results"}:
                raise ValueError
            args[option] = 1 if option == "page" else min(20, props[option].get("maximum", 20))
    return args


def _profile_text(profile: dict) -> str:
    # Never send the source document, filename, name, phone number or email.
    fields = []
    for name in ("roles", "skills", "education"):
        if profile.get(name):
            fields.append(f"{name.title()}: {', '.join(profile[name])}")
    if profile.get("experienceYears") is not None:
        fields.append(f"Experience: {profile['experienceYears']} years")
    return "\n".join(fields)


def _plain_job_rows(text):
    headings = list(re.finditer(r"(?m)^[ \t]*(?:\d+[.)][ \t]*)?\*\*([^*\r\n]+)\*\*(?:[ \t]+at[ \t]+([^\r\n]+))?[ \t]*\r?$", text))
    rows = []
    for i, heading in enumerate(headings):
        end = headings[i+1].start() if i+1 < len(headings) else len(text)
        block = text[heading.end():end]
        link = re.search(r"(?im)^[ \t]*Apply[ \t]*:[ \t]*(?:\[[^\]\r\n]+\]\()?(https://[^\s)<>]+)", block)
        if not link:
            continue
        row = {"title": heading.group(1).strip(), "url": link.group(1)}
        if heading.group(2):
            row["company"] = heading.group(2).strip()
        for label, field in (("Mode", "workMode"), ("Location", "location"), ("Experience", "experience"), ("Skills", "requiredSkills")):
            match = re.search(r"(?im)(?:^|\|)[ \t]*" + label + r":[ \t]*([^|\r\n]+)", block)
            if match:
                row[field] = match.group(1).strip()
        if row.get("experience"):
            row["description"] = "Experience: " + row["experience"]
        rows.append(row)
    return rows


def _rows(data) -> list[dict]:
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        fields = ("jobs", "results", "data", "matches", "items", "result", "openings", "recommendations")
        for field in fields:
            if isinstance(data.get(field), (list, dict)):
                return _rows(data[field])
        if any(key in data for key in ("title", "job_title", "jobTitle", "role", "position")):
            return [data]
        for field in fields:
            if isinstance(data.get(field), str):
                return _rows(data[field])
        if data.get("total") == 0 or data.get("count") == 0:
            return []
    if isinstance(data, str):
        text = re.sub(r"^\s*~~~(?:json)?\s*|\s*~~~\s*$", "", data.replace(chr(96) * 3, "~~~")).strip()
        try:
            return _rows(json.loads(text))
        except json.JSONDecodeError:
            if re.search(r"(?i)\b(?:no (?:matching |relevant )?(?:jobs|openings|results|matches)|0 jobs)\b", text):
                return []
            plain = _plain_job_rows(text)
            if plain:
                return plain
            # Some servers send a human-readable list of [title](https://...) entries.
            links = re.findall(r"\[([^\]\n]+)\]\((https://[^\s)]+)\)", text)
            rows = [{"title": title, "url": link} for title, link in links
                    if not re.fullmatch(r"(?i)(?:apply(?: now)?|view(?: job)?|link|details)", title.strip())]
            if rows:
                return rows
    raise ValueError


def _portal_rows(result: dict) -> list[dict]:
    candidates = [result.get("structuredContent")]
    candidates.extend(block["text"] for block in result.get("content", []) if block.get("type") == "text")
    rows, recognized = [], False
    for i, value in enumerate(candidates):
        try:
            rows.extend(_rows(value))
            recognized = True
            if i == 0:
                return rows
        except ValueError:
            continue
    if not recognized:
        raise ValueError
    return rows


def _field(row: dict, *keys: str) -> str:
    for key in keys:
        value = row.get(key)
        if value is None or value == "":
            continue
        if isinstance(value, dict):
            value = value.get("name", "")
        if isinstance(value, list):
            return ", ".join(_field({"i": item}, "i") for item in value)
        return str(value).strip()
    return ""


def _minimum_years(row: dict, description: str) -> float | None:
    raw = _field(row, "minExperience", "min_experience", "experience", "experienceRequired",
                 "experience_required", "experienceYears", "min_experience_years")
    text = raw or description
    if re.search(r"(?i)\b(?:freshers?|new graduates?|no experience)\b", text):
        return 0
    match = re.search(r"(?i)\b(\d{1,3}(?:\.\d+)?)\+?(?:\s*(?:[-–]|to)\s*\d+(?:\.\d+)?)?"
                      r"\s*(years?|yrs?|months?|mos?)\b", text)
    if match:
        return round(float(match[1]) / (12 if match[2].lower().startswith("m") else 1), 3)
    if match := re.fullmatch(r"(\d{1,2}(?:\.\d+)?)\+?(?:\s*[-–]\s*\d+)?", raw):
        return float(match[1])
    return None


def _skill_key(label):
    label = " ".join(str(label).strip().split())
    for name, pattern in SKILLS.items():
        if label.casefold() == name.casefold() or pattern.fullmatch(label):
            return name.casefold()
    return label.casefold()


def _listed_skills(row, description):
    for field in ("requiredSkills", "required_skills", "skills", "technologies", "tags"):
        value = row.get(field)
        if isinstance(value, str):
            values = re.split(r"[,;\r\n]+", value)
        elif isinstance(value, list):
            values = [v for v in value if isinstance(v, str)]
        else:
            continue
        unique = {}
        for label in values:
            label = label.strip(" \t-*")
            if label:
                unique.setdefault(_skill_key(label), label)
        if unique:
            return list(unique.values())
    # Do not infer requirements from a job title.
    return recognize(description, SKILLS)


def _rank(row: dict, title: str, profile: dict) -> dict:
    description = _field(row, "description", "jobDescription", "job_description", "requirements")
    skills = _field(row, "requiredSkills", "required_skills", "skills", "technologies", "tags")
    requirements = _listed_skills(row, description)
    known = {_skill_key(name) for name in profile.get("skills", [])}
    matched = [name for name in requirements if _skill_key(name) in known]
    gaps = [name for name in requirements if _skill_key(name) not in known]
    reasons = []
    earned = available = 0
    # Omit dimensions absent from the listing. Missing résumé evidence earns no credit.
    if requirements:
        available += 60
        earned += 60 * len(matched) / len(requirements)
        reasons.append(f"{len(matched)} of {len(requirements)} listed skills documented")
    years = _minimum_years(row, description)
    if years is not None:
        available += 25
        actual = profile.get("experienceYears")
        if not years or (actual is not None and actual >= years):
            earned += 25
            reasons.append("Open to new graduates" if not years else f"Meets the {years:g}+ year minimum")
        else:
            reasons.append(f"{years:g}+ years requested, experience unverified" if actual is None
                           else f"{years:g}+ years requested, {actual:g} documented")
    education = _field(row, "education", "qualification", "qualifications", "degree") or description
    accepted = set(recognize(education, DEGREES))
    if re.search(r"(?i)\b(?:engineering degree|degree in engineering)\b", education):
        accepted.update(("B.Tech", "B.E.", "M.Tech"))
    if "Bachelor's degree" in accepted:
        accepted.update(("B.Tech", "B.E.", "B.Sc.", "B.Com", "BBA", "BCA"))
    if "Master's degree" in accepted:
        accepted.update(("M.Tech", "M.Sc.", "MBA", "MCA"))
    if accepted:
        available += 15
        if accepted.intersection(profile.get("education", [])):
            earned += 15
            reasons.append("Degree matches the listing")
        else:
            reasons.append("Requested degree unverified")
    return {"score": round(100 * len(matched) / len(requirements)) if requirements else None,
            "fitScore": round(100 * earned / available) if available else None,
            "matched": matched, "gaps": gaps, "reasons": reasons}


def _safe_link(link: str) -> bool:
    try:
        parsed = urlsplit(link)
        return bool(parsed.scheme == "https" and parsed.hostname and parsed.username is None
                    and not re.search(r"[\s\\\x00-\x1f]", link)
                    and "/mcp/" not in link.lower() and len(link) <= 2048)
    except ValueError:
        return False


def _recommend(rows: list[dict], profile: dict | None, location: str, query: str) -> list[dict]:
    jobs, seen, readable = [], set(), False
    for row in rows[:250]:
        if not isinstance(row, dict):
            continue
        title = _field(row, "title", "job_title", "jobTitle", "role", "position")[:180]
        link = _field(row, "jobLink", "job_link", "jobUrl", "job_url", "url", "link",
                      "apply_url", "applyUrl", "applyLink", "apply_link", "applicationUrl", "application_link")
        if not title or not _safe_link(link) or link in seen:
            continue
        readable = True
        city = _field(row, "location", "locations", "job_location", "jobLocation", "city")[:160]
        mode = _field(row, "workMode", "work_mode", "locationType")
        if mode and mode.casefold() not in city.casefold():
            city = ", ".join(filter(None, (city, mode[:60])))
        if location and not re.search(r"(?<!\w)" + re.escape(location) + r"(?!\w)", city, re.I):
            continue
        seen.add(link)
        job = {"title": title, "url": link, "location": city,
               "company": _field(row, "company", "companyName", "company_name", "organization")[:140]}
        if profile:
            job.update(_rank(row, title, profile))
        else:
            job.update(score=None, matched=[], gaps=[], reasons=[])
        jobs.append(job)
    if rows and not readable:
        raise ValueError  # Unreadable responses are not confirmed zero matches.
    if profile:
        # Use the requested role only to break score ties. Preserve portal order otherwise.
        words = set(re.findall(r"[\w+#]+", query.lower()))
        jobs.sort(key=lambda j: (j["score"] if j["score"] is not None else -1,
                                 len(words.intersection(j["title"].lower().split()))), reverse=True)
    return jobs


def search_jobs(query: str, profile: dict | None = None, location: str = "") -> dict:
    """Search the portal. Errors expose neither MCP credentials nor third-party response bodies."""
    endpoint = os.environ.get("ALUMNX_MCP_URL", "").strip()
    if not endpoint:
        return {"jobs": [], "status": "unconfigured",
                "message": "Alumnx Jobs isn’t connected yet. Connect the jobs portal to search live openings."}
    try:
        name = RESUME if profile else KEYWORD
        value = _profile_text(profile) if profile else query.strip()[:160]
        if not value:
            raise ValueError
        response = _Portal(endpoint).search(name, value, location)
        if endpoint in json.dumps(response):
            raise ValueError
        jobs = _recommend(_portal_rows(response), profile, location.strip(), query)
    except Exception:
        return {"jobs": [], "status": "error",
                "message": "I couldn’t complete the Alumnx Jobs search. Please try again."}
    if not jobs:
        return {"jobs": [], "status": "empty",
                "message": "No openings matched those filters. Try another role or broaden the location."}
    label = "opening" if len(jobs) == 1 else "openings"
    message = f"I found {len(jobs)} {label} on Alumnx Jobs."
    if profile:
        message += " Scores measure listed skill matches, not hiring odds. Experience and education are shown separately."
    return {"jobs": jobs, "status": "ok", "message": message}
