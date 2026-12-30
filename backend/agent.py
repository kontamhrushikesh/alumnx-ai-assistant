"""Translate conversation turns into bounded knowledge, profile, and search operations."""
import re

from . import jobs, knowledge
from .model import Model, evaluate, local

JOB = re.compile(r"\b(jobs?|vacanc(?:y|ies)|opening[s]?|roles?|positions?|opportunities|hiring)\b", re.I)
PROFILE = re.compile(r"\b((?:my |the |this )?(?:r[eé]sum[eé]|cv|profile)|my skills)\b", re.I)
FIND = re.compile(r"\b(find|search|show|recommend|suggest|list|looking for|look for|any|get|matching)\b", re.I)
CITY = re.compile(r"\s+(?:in|near|based in)\s+([a-zA-Z .-]{2,48})$", re.I)
THANKS = re.compile(r"(?:great |okay |ok )?(?:thanks|thank you|thank you so much|that helped|perfect|awesome)")


def latest(history, field):
    return next((m[field] for m in reversed(history) if m.get(field)), None)


def search_terms(question):
    q = re.sub(r"\b(?:for me|please)\b", "", question, flags=re.I).strip(" ?!.")
    city = CITY.search(q)
    location = city[1].strip() if city else ""
    if city:
        q = q[:city.start()]
    if re.search(r"\bremote\b", q, re.I):
        location = "Remote"
        q = re.sub(r"\bremote\b", "", q, flags=re.I)
    q = PROFILE.sub("", FIND.sub("", JOB.sub("", q)))
    q = re.sub(r"\b(please|me|can|you|are|there|a|the|some|for|as|with|based|on|using|that|match|my|by|to|alumnx|available|only)\b", "", q, flags=re.I)
    return " ".join(q.split())[:110], location


def find_jobs(query, profile, location, model):
    # A chat message might contain contact details or a private link. Ask for a
    # short search phrase before sending anything to the jobs service.
    if re.search(r"@|https?://|www\.|(?:\d[ .-]?){7,}|[\r\n]", query + " " + location, re.I):
        return dict(category="Job search", text="Please search with just a role, skill or city. Leave out contact details and links.",
                    needsRole=True)
    if not profile and not query:
        return dict(category="Job search", text="Which role or skill should I search for?",
                    followups=["Find AI Engineer jobs", "Find Python jobs", "Find React developer jobs"],
                    needsRole=True)
    result = jobs.search_jobs(query, profile, location)
    model.stages.append(local("Résumé search" if profile else "Keyword search"))
    if result["jobs"]:
        model.stages.append(local("Filter and rank"))
    return dict(category="Job search", text=result["message"], jobs=result["jobs"],
                jobStatus=result["status"], search={"query": query, "location": location,
                                                      "byProfile": bool(profile)})


def review(profile):
    return dict(category="Résumé", text="Here’s what I found in your résumé. You can use this profile to search for matching roles.",
                profile=profile, followups=["Find jobs matching my résumé"])


def respond(question, history, *, mode="chat", query="", location="", profile=None):
    model = Model()
    model.stages.append(local("Route request"))
    previous = history[-1] if history else {}
    saved_profile = latest(history, "profile")
    prior_search = latest(history, "search")
    lower = question.lower().strip(" ?.!")
    knowledge_request = re.search(r"talent hunt|hackathon|jobs? portal|jobs? board|\bprograms?\b|course|cohort|placement|founder|guarantee|job support|what (?:is|does).*role", lower)
    profile_match = PROFILE.search(lower) or (re.search(r"\b(for me|matching)\b", lower)
                                             and not search_terms(question)[0])
    search_requested = (JOB.search(question) and (FIND.search(question) or len(question.split()) <= 8)
                        or FIND.search(question) and re.search(r"\b(engineer|developer|data scientist|designer|analyst|internship)s?\b", lower))
    if profile is not None:
        model.stages.append(local("Extract résumé"))
        reply = review(profile)
        if mode == "match":
            match = find_jobs("", profile, location, model)
            reply.update(match)
            reply["text"] = "I extracted your profile. " + match["text"]
    elif mode == "keyword":
        reply = find_jobs(query, None, location, model)
    elif THANKS.fullmatch(lower):
        reply = dict(text="You’re welcome! What else would you like to explore?", category="Other")
    elif mode == "match" or (not knowledge_request and profile_match and JOB.search(lower)):
        if saved_profile:
            _, city = search_terms(question)
            reply = find_jobs("", saved_profile, location or city, model)
        else:
            reply = dict(text="Attach your résumé as a PDF or DOCX so I can match your skills to openings.",
                         category="Résumé", needsResume=True)
    elif prior_search and re.fullmatch(r"(?:what about |only |show |how about )?(?:remote(?: only)?|in [a-z .-]{2,40}|anywhere|all locations|try again)", lower):
        city = re.sub(r"^(?:(?:what about|only|show|how about) )?(?:in )?", "", lower).removesuffix(" only")
        if city in ("anywhere", "all locations"):
            city = ""
        elif city == "try again":
            city = prior_search["location"]
        reply = find_jobs(prior_search["query"], saved_profile if prior_search["byProfile"] else None, city, model)
    elif not knowledge_request and (search_requested or (previous.get("needsRole") and len(question.split()) <= 6
                                                         and not re.match(r"^(?:what|when|who|how|help|hi|hello)\b", lower))):
        terms, city = search_terms(question)
        reply = find_jobs(terms, None, city, model)
    elif not knowledge_request and (PROFILE.search(lower) or re.search(r"\bmy (experience|education|qualifications)\b", lower)):
        reply = review(saved_profile) if saved_profile else dict(
            text="Attach a résumé and I’ll identify skills, experience and qualifications. Choose a PDF or DOCX with selectable text.",
            category="Résumé", needsResume=True)
    else:
        model.stages.append(local("Source lookup"))
        reply = knowledge.answer(question, history, model.generate if model.key else None,
                                 private=model.is_hunt)
    sentiment, source = evaluate(model, history, question, reply["text"],
                                 local_only=profile is not None or reply["category"] in {"Résumé", "Job search"})
    return dict(**reply, role="assistant", sentiment=sentiment, sentimentSource=source,
                stages=model.stages, modelUnavailable=model.failed, gatewayReason=model.reason)
