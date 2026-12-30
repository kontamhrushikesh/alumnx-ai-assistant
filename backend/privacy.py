"""The hunt gateway logs prompts. Send only fixed labels and local candidate IDs."""
from __future__ import annotations

import json
import re

# The keys, never the matched words, are used on the wire. Keeping them in a
# fixed order also prevents accidental reconstruction of a sentence.
_TOPICS = {
    "programs": "accelerator course courses program programs plans training",
    "mentoring": "mentor mentoring mentorship personalised personalized",
    "pricing": "fee fees cost costs price pricing pay tuition gst",
    "timing": "batch cohorts cohort dates date schedule sessions start starts time when",
    "duration": "long duration length hours week weeks months lasts",
    "requirements": "eligibility eligible prerequisites apply requirements join beginners",
    "syllabus": "teach teaches cover covers taught learn curriculum syllabus topics skills",
    "projects": "project projects capstone weekly build",
    "outcomes": "alumni success stories outcomes testimonials",
    "career support": "placement placements support interview interviews referral",
    "careers": "career careers roles role roadmap engineer engineering",
    "organization": "alumnx labs company organization founded founder",
    "forward deployment": "fde deployed deployment",
    "automation": "agent agents agentic tools",
    "language models": "llm llms models prompts prompting",
    "retrieval": "rag embeddings retrieval",
    "tool protocol": "mcp",
    "programming": "python coding programming",
    "databases": "sql databases",
    "hosting": "cloud hosting",
    "orchestration": "langchain",
}
_CUES = {
    "gratitude": "thanks thank",
    "praise": "good great helpful useful perfect amazing awesome excellent satisfied happy",
    "resolved": "works solved helped fixed understood clear",
    "criticism": "bad wrong incorrect irrelevant poor useless terrible misunderstood",
    "frustration": "unhappy disappointed frustrated confused frustrating stuck",
    "negation": "not never isn't wasn't didn't doesn't",
    "persistence": "again still same",
    "greeting": "hi hey hello",
    "reference to earlier answer": "first second third previous earlier",
}
_LINKING = frozenset(
    "a about ai all an and any are as at be by can could details did do does for from get "
    "give has have how i in include included includes is it its list many me more much "
    "next of offer offers on one ones or please provide show some tell than that the "
    "their them there these they this those to was what which who will with would you "
    "your but answer reply help now really so very yes no okay ok".split()
)
_WORDS = {label: frozenset(aliases.split()) for label, aliases in {**_TOPICS, **_CUES}.items()}
_ALLOWED = _LINKING.union(*_WORDS.values())


def _approved_words(question: str) -> set[str]:
    # Unknown vocabulary, links, numbers, attachments and pasted prose stay local.
    text = question.strip().lower().replace("’", "'").rstrip("!?.,")
    if not re.fullmatch(r"[a-z' ,]{1,240}", text):
        return set()
    words = set(text.replace(",", " ").split())
    return words if words <= _ALLOWED else set()


def _labels(words, vocabulary):
    return [label for label in vocabulary if words & _WORDS[label]]


def knowledge_prompt(question: str, candidates) -> str | None:
    """Rerank already matched local passages by topic. Excerpts never leave the server."""
    topics = _labels(_approved_words(question), _TOPICS)
    if not topics or len(candidates) < 2:
        return None
    choices = {}
    for index, passage in enumerate(candidates, 1):
        words = set(re.findall("[a-z]+", f"{passage.title} {passage.topic} {passage.text}".lower()))
        tags = _labels(words, _TOPICS)
        if not tags:
            return None
        choices[index] = tags
    if len({tuple(tags) for tags in choices.values()}) < 2:
        return None
    return ('Rank matching topic sets by relevance to the requested topics. '
            'Return up to four IDs as JSON {"ids":[1,2]} or {"ids":[]} if unrelated.\n'
            + json.dumps({"requested": topics, "choices": choices}, separators=(",", ":")))


def sentiment_prompt(question: str, history: list[dict]) -> str | None:
    """Summarize the current turn and context with a closed set of signals."""
    words = _approved_words(question)
    if not words:
        return None
    cues = _labels(words, _CUES)
    if _labels(words, _TOPICS):
        cues.append("information request")
    if not cues:
        return None
    if any(m.get("role") == "user" and m.get("text", "").casefold() == question.casefold()
           for m in history[-6:]):
        cues.append("repeated request")
    previous = next((m for m in reversed(history[-6:]) if m.get("role") == "assistant"), {})
    rating = {"happy": "positive", "neutral": "neutral", "unhappy": "negative"}.get(previous.get("feedback"))
    if rating:
        cues.append("previous response rated " + rating)
    return ("Infer current user sentiment from these signals. Use neutral if unclear. "
            "Reply only positive, neutral or negative.\n" + ", ".join(cues))
