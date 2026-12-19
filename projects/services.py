"""Project transitions. Run network calls before committing a revision."""
from copy import deepcopy
import csv

import httpx

from django.core.exceptions import ValidationError
from django.core.validators import validate_email

from app import intake, leads, pipeline
from app.llm import LLMError


def require(condition, message):
    if not condition:
        raise ValidationError(message)


def text(value, limit=2000):
    require(isinstance(value, str) and len(value) <= limit and "\x00" not in value,
            f"Enter text up to {limit} characters.")
    return value.strip()


def contacts(post, files):
    upload = files.get("leads_csv")
    people = []
    if upload:
        require(upload.size <= 2_000_000, "Use a CSV under 2 MB.")
        try:
            people = leads.parse_csv(upload.read().decode("utf-8-sig"), "csv")
        except (csv.Error, UnicodeError):
            raise ValidationError("Upload a UTF-8 CSV with column headers.")
        require(people, "Include a company_name or company_domain column with at least one value.")
    sample = post.get("use_sample") == "true"
    if sample:
        people.extend(leads.load_sample())
    require(len(people) <= 50, "Choose up to 50 contacts per project, including samples.")
    for person in people:
        contact = person["contact"]
        if contact["email_status"] == "valid":
            try:
                validate_email(contact["email"] or "")
            except ValidationError:
                contact["email_status"] = "invalid"
    return {"contacts": people, "sample": sample, "csv": upload.name if upload else "",
            "suppression": text(post.get("do_not_contact", ""), 10000),
            "sender": {k: text(post.get("sender_" + k, ""), 500)
                       for k in ("name", "title", "email", "postal_address")}}


def analyze(post, files):
    info = {k: text(post.get(k, ""), limit) for k, limit in
            (("company_name", 180), ("website_url", 2048), ("pitch_text", 6000),
             ("goal", 2000), ("target_preferences", 2000), ("competitors", 1000))}
    require(info["company_name"], "Enter your company name.")
    setup = contacts(post, files)
    warnings = []
    deck = files.get("deck")
    details = {}
    info["deck"] = None
    if deck:
        require(deck.size <= intake.MAX_DECK_BYTES, "Use a PDF or PPTX up to 25 MB.")
        try:
            info["deck"] = intake.extract_deck(deck.name, deck.read())
        except Exception as exc:
            raise ValidationError("Cannot read this deck. Choose an unlocked PDF or PPTX up to 25 MB.") from exc
        details = info["deck"]
        images = {img["label"] for img in details["images"]}
        if images:
            warnings.append(f"{len(images)} image-only slide(s) sent to Gemini as images: "
                            + ", ".join(sorted(images)))
        skipped = [str(n) for n in details["image_only_slides"] if f"deck:slide-{n}" not in images]
        if skipped:
            warnings.append("Skipped slides without readable text or images: " + ", ".join(skipped))
    info["site"] = {"pages": [], "skipped": []}
    if info["website_url"]:
        try:
            info["site"] = intake.crawl_site(info["website_url"])
        except (ValueError, OSError, httpx.InvalidURL, httpx.HTTPError):
            warnings.append("Could not access this site. Only public websites are supported.")
        if not info["site"]["pages"]:
            warnings.append("No website pages were read.")
    require(info["site"]["pages"] or info["pitch_text"] or
            details.get("images") or any(s["text"] for s in details.get("slides", [])),
            "Add a pitch, a readable public website or a readable PDF or PPTX.")
    profile = pipeline.classify(info)
    questions = pipeline.questions(profile)
    # Keep source references, not raw uploads, images or scraped page content.
    for page in info["site"]["pages"]:
        page.pop("text", None)
    if deck:
        for image in details["images"]:
            image.pop("b64", None)
        for slide in details["slides"]:
            slide["chars"] = len(slide.pop("text"))
    return {"intake": info, "profile": profile, "questions": questions, "warnings": warnings,
            "setup": setup, "answers": {}, "edits": {}}


def update_inputs(state, data):
    profile = deepcopy(state["profile"])
    edits = data.get("edits", {})
    answers = data.get("answers", {})
    require(isinstance(edits, dict) and isinstance(answers, dict), "Check your answers.")
    for key, value in edits.items():
        require(key in pipeline.PROFILE_FIELDS, "Unknown profile field.")
        value = text(value)
        if value and value != profile[key]["value"]:
            profile[key] = {"value": value, "confidence": 1.0, "source": "founder", "evidence": "Founder edit"}
    clean = {}
    for question in state["questions"]:
        key = question["id"]
        answer = answers.get(key, "")
        clean[key] = [text(v) for v in answer] if isinstance(answer, list) else text(answer)
    if state.get("strategy") and (state["answers"] != clean or state["edits"] != edits):
        state["stale"] = True
    state.update(edits=edits, answers=clean)
    return pipeline.build_context_packet(state["intake"], profile, state["questions"], clean)


def strategy(state, data):
    packet = update_inputs(state, data)
    result = pipeline.strategy(packet)
    for key in ("competitors", "leads", "drafts", "sender", "dropped", "footer"):
        state.pop(key, None)
    state.update(packet=packet, strategy=result, stale=False)


def research(state):
    names = [n.strip() for n in state["intake"]["competitors"].split(",") if n.strip()]
    names.extend(n for n in state["profile"]["competitors_mentioned"] if n not in names)
    state["competitors"] = pipeline.competitors(state["packet"], names[:6])


def generate_drafts(state, post, files):
    setup = contacts(post, files)
    if not files.get("leads_csv") and post.get("keep_csv") == "true":
        setup["contacts"] += [p for p in state["setup"]["contacts"] if p["origin"] == "csv"]
        setup["csv"] = state["setup"]["csv"]
    require(0 < len(setup["contacts"]) <= 50, "Add 1–50 contacts from a CSV or choose sample leads.")
    sender = dict(setup["sender"], company=state["intake"]["company_name"])
    require(sender["name"] and sender["postal_address"], "Add a sender name and postal address.")
    validate_email(sender["email"])
    kept, dropped = leads.dedupe_and_suppress(setup["contacts"], leads.parse_suppression(setup["suppression"]))
    require(kept, "No contacts remain after suppression. Check your list.")
    scored, drafts = [], []
    for i in range(0, len(kept), 8):
        scored.extend(pipeline.score_leads(state["packet"], state["strategy"], kept[i:i+8]))
    scored.sort(key=lambda lead: lead["score"]["total"], reverse=True)
    for i in range(0, len(scored), 5):
        batch = pipeline.draft_sequences(state["packet"], state["strategy"], scored[i:i+5], sender)
        for draft in batch:
            if [e["day"] for e in draft["emails"]] != [0, 3, 7]:
                raise LLMError("Incomplete email sequence")
            draft["lead_index"] = len(drafts)
            drafts.append(draft)
    state.update(setup=setup, sender=sender, leads=scored, dropped=dropped, drafts=drafts,
                 footer=pipeline.footer(sender))


def review(state, data):
    index = data.get("index")
    require(type(index) is int and 0 <= index < len(state.get("drafts", [])), "Select a draft.")
    draft = state["drafts"][index]
    approved = data.get("approved")
    require(type(approved) is bool, "Select an approval status.")
    require(not approved or draft["sendable"], "Only email addresses marked valid may be approved.")
    emails = data.get("emails")
    require(isinstance(emails, list) and len(emails) == 3, "Review all three messages.")
    for old, new in zip(draft["emails"], emails):
        require(isinstance(new, dict), "Check the messages.")
        subject = text(new.get("subject"), 300)
        body = text(new.get("body"), 6000)
        require(subject and body and "\n" not in subject and "\r" not in subject,
                "Each email needs a single-line subject and a message.")
        old.update(subject=subject, body=body + state["footer"])
    draft["status"] = "approved" if approved else "pending_approval"
