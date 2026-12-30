"""Local, in-memory extraction. Only normalized professional facts leave this module."""
from __future__ import annotations

import re
from datetime import date
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree
from zipfile import ZipFile

from pypdf import PdfReader

MAX_UPLOAD = 5 * 1024 * 1024
MAX_TEXT = 150_000


def _pdf(data: bytes) -> str:
    if not data.startswith(b"%PDF-"):
        raise ValueError
    document = PdfReader(BytesIO(data))
    if document.is_encrypted or len(document.pages) > 20:
        raise ValueError
    return "\n".join(page.extract_text() or "" for page in document.pages)


def _word(data: bytes) -> str:
    # Only read the document's text. Do not open attachments, macros or external resources.
    with ZipFile(BytesIO(data)) as archive:
        if len(archive.infolist()) > 1000:
            raise ValueError
        with archive.open("word/document.xml") as body:
            xml = body.read(MAX_UPLOAD + 1)
    if len(xml) > MAX_UPLOAD or b"<!DOCTYPE" in xml.replace(b"\x00", b"").upper():
        raise ValueError
    root = ElementTree.fromstring(xml)
    return "\n".join("".join(t.text or "" for t in p.iterfind(".//{*}t"))
                     for p in root.iterfind(".//{*}p"))


def _patterns(labels: str, aliases: dict[str, str]) -> dict[str, re.Pattern]:
    terms = {label: re.escape(label) for label in labels.split("|")}
    terms.update(aliases)
    return {name: re.compile(r"(?<![\w])(?:" + pattern + r")(?![\w])", re.I)
            for name, pattern in terms.items()}


SKILLS = _patterns(
    "Python|SQL|FastAPI|Flask|Django|Docker|Git|GitHub|GitLab|Java|Spring Boot|"
    "C++|C#|Go|Rust|Ruby|PHP|Swift|Kotlin|Scala|Dart|Flutter|Android|iOS|"
    "HTML|CSS|Sass|Angular|React Native|NestJS|Express|Laravel|GraphQL|Redis|"
    "MySQL|MongoDB|SQLite|Oracle|Snowflake|Databricks|Hadoop|Spark|PySpark|"
    "ETL|Airflow|dbt|Kafka|Azure|Linux|Bash|Jenkins|Terraform|Ansible|"
    "Excel|Tableau|Looker|Pandas|NumPy|PyTorch|TensorFlow|Keras|OpenCV|"
    "LangChain|LangGraph|LlamaIndex|Gemini|OpenAI|Hugging Face|MLOps|"
    "Deep Learning|Computer Vision|Vector Search|Prompt Engineering|Statistics|"
    "Selenium|Playwright|Cypress|Pytest|Jest|JUnit|Postman|Jira|Agile|Scrum|"
    "Figma|UX|UI|Photoshop|SEO|Salesforce|PowerPoint|Data Analysis|Power Apps|"
    "Product Management|Project Management|Digital Marketing|Sales|Communication",
    {
        "JavaScript": r"javascript|(?<!\.)js",
        "Go": r"golang|(?-i:Go)",
        "TypeScript": r"typescript|ts",
        "React": r"react(?:\.?js)?",
        "Vue.js": r"vue(?:\.?js)?",
        "Node.js": r"node\.?js|node js",
        "Next.js": r"next\.?js|next js",
        "Tailwind CSS": r"tailwind(?:\s*css)?",
        ".NET": r"\.net(?:\s+core)?|dotnet",
        "REST APIs": r"rest(?:ful)?(?:\s+apis?)?",
        "PostgreSQL": r"postgres(?:ql)?",
        "Kubernetes": r"kubernetes|k8s",
        "AWS": r"aws|amazon web services",
        "GCP": r"gcp|google cloud(?: platform)?",
        "CI/CD": r"ci\s*[/&-]\s*cd",
        "Power BI": r"power\s*bi",
        "scikit-learn": r"scikit[- ]learn|sklearn",
        "Machine Learning": r"machine learning|ml",
        "Generative AI": r"gen(?:erative)?\s*ai",
        "NLP": r"natural language processing|nlp",
        "LLMs": r"llms?|large language models?",
        "RAG": r"rag|retrieval[- ]augmented generation",
    },
)

DEGREES = _patterns("MBA|BBA|BCA|MCA|Diploma|Associate Degree", {
    "B.Tech": r"b\.?\s*tech|bachelor of technology",
    "M.Tech": r"m\.?\s*tech|master of technology",
    "B.E.": r"b\.\s*e|bachelor of engineering",
    "B.Sc.": r"b\.?\s*sc|bachelor of science",
    "M.Sc.": r"m\.?\s*sc|master of science",
    "B.Com": r"b\.?\s*com|bachelor of commerce",
    "PhD": r"ph\.?\s*d|doctorate",
    "Bachelor's degree": r"bachelor(?:['’]s)?(?: degree)?(?! of)",
    "Master's degree": r"master(?:['’]s)? degree|master['’]s(?! of)",
})

ROLES = _patterns(
    "Software Engineer|Software Developer|Data Scientist|Data Analyst|Data Engineer|"
    "AI Engineer|AI Developer|DevOps Engineer|Cloud Engineer|QA Engineer|"
    "Product Manager|Project Manager|Business Analyst|Product Designer|"
    "UI Designer|UX Designer|Research Assistant|Sales Executive|Intern",
    {
        "Forward Deployed Engineer": r"forward deployed engineer|fde",
        "ML Engineer": r"(?:ml|machine learning) engineer",
        "Backend Developer": r"back[- ]?end (?:developer|engineer)",
        "Frontend Developer": r"front[- ]?end (?:developer|engineer)",
        "Full Stack Developer": r"full[- ]?stack (?:developer|engineer)",
        "Web Developer": r"web (?:developer|engineer)",
        "Python Developer": r"python (?:developer|engineer)",
    },
)



# Additional explicit skills and aliases for common AI/data roles.
for label, pattern in {
    "Groq": r"Groq", "Pydantic": r"Pydantic", "SQLAlchemy": r"SQLAlchemy",
    "Streamlit": r"Streamlit", "Vector Databases": r"vector\s*(?:databases?|dbs?)",
    "Agentic AI": r"agentic\s+ai", "AI Agents": r"ai\s+agents?",
    "Data Engineering": r"data\s+engineering", "Data Pipelines": r"data\s+pipelines?",
    "Azure OpenAI": r"azure\s+openai", "Technical Writing": r"technical\s+writing",
    "Model Context Protocol": r"model\s+context\s+protocol|MCP",
    "Microsoft Copilot Studio": r"(?:Microsoft\s+)?Copilot\s+Studio",
    "ML Algorithms": r"(?:machine\s+learning|ML)\s+algorithms?",
}.items():
    SKILLS[label] = re.compile(r"(?<!\w)(?:" + pattern + r")(?!\w)", re.I)

def recognize(text: str, patterns: dict[str, re.Pattern]) -> list[str]:
    hits = [(match.start(), name) for name, pattern in patterns.items()
            if (match := pattern.search(text))]
    return [name for _, name in sorted(hits)]


def _experience(text: str) -> float | None:
    explicit = re.search(
        r"(?i)\b(?:experience\s*[:\-]?\s*(\d{1,2}(?:\.\d+)?)\+?\s*(?:years?|yrs?)|"
        r"(\d{1,2}(?:\.\d+)?)\+?\s*(?:years?|yrs?)\b(?:\s+of)?(?:\s+\w+){0,3}\s+experience)", text)
    if explicit:
        return float(explicit.group(1) or explicit.group(2))
    months = re.search(r"(?i)\b(?:experience\s*[:\-]?\s*(\d{1,3})\+?\s*months?\b|"
                       r"(\d{1,3})\+?\s*months?\s+(?:of\s+)?(?:work\s+)?experience\b)", text)
    if months:
        return round(int(months[1] or months[2]) / 12, 3)

    # Count unique employed months to avoid doubling concurrent jobs and internships.
    names = "jan feb mar apr may jun jul aug sep oct nov dec".split()
    stamp = r"(?:(?:" + "|".join(names) + r")[a-z]*\.?\s+)?(?:19|20)\d{2}"
    period = re.compile(fr"({stamp})\s*(?:-|–|—|to)\s*({stamp}|present|current|now)\b", re.I)
    now = date.today()
    current = now.year * 12 + now.month - 1

    def index(value: str) -> int:
        if not value[-1].isdigit():
            return current
        month = names.index(value[:3].lower()) if len(value) > 4 else 0
        return int(value[-4:]) * 12 + month

    employed = set()
    work = False
    for line in text.splitlines():
        if re.match(r"(?i)^\s*(?:(?:professional|work|relevant|industry)\s+)?(?:experience|employment|work history|internships)\b", line):
            work = True
        elif re.match(r"(?i)^\s*(?:education|qualifications|skills|projects|certifications|awards)\b", line):
            work = False
        if work:
            for start, end in period.findall(line):
                # Treat dates as elapsed months. Count a same-month internship once.
                first, last = index(start), min(current, index(end))
                if first <= last:
                    employed.update(range(first, max(first + 1, last)))
    if employed:
        return round(len(employed) / 12, 3)
    if re.search(r"(?i)\b(?:fresher|no (?:prior |work )?experience)\b", text):
        return 0
    return None


def parse_resume(data: bytes, filename: str) -> dict:
    """Validate an upload and return only normalized skills, years, education and roles."""
    if not data or len(data) > MAX_UPLOAD:
        raise ValueError("Choose a non-empty résumé up to 5 MB.")
    extension = Path(filename).suffix.lower()
    if extension not in {".pdf", ".docx"}:
        raise ValueError("Choose a PDF or a Word document saved as .docx.")
    try:
        text = (_pdf if extension == ".pdf" else _word)(data)
    except Exception:
        # Parser errors may contain file content and must not propagate to chat or logs.
        raise ValueError("I couldn’t read that file. Use an unlocked PDF of up to 20 pages or a DOCX.") from None
    if len(text) > MAX_TEXT or len(text.strip()) < 12:
        raise ValueError("Choose a shorter résumé with selectable text. Scanned images need OCR first.")
    text = re.sub(r"https?://\S+|\S+@\S+", " ", text, flags=re.I)
    text = re.sub(r"(?i)\b(react|node|next|vue)\.js\b", r"\1JS", text)
    profile = {
        "skills": recognize(text, SKILLS),
        "experienceYears": _experience(text),
        "education": recognize(text, DEGREES),
        "roles": recognize(text, ROLES),
    }
    if not any(profile.values()) and profile["experienceYears"] is None:
        raise ValueError("I couldn’t identify professional details. Try a résumé with clear skills, roles or education.")
    return profile
