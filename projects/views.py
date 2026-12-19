import json
import logging
import os
import re
from functools import wraps

from django.core.cache import cache
from django.core.exceptions import ValidationError
from django.db import transaction
from django.http import HttpResponse, JsonResponse
from django.utils import timezone
from django.views.decorators.cache import never_cache

from app import llm, report
from . import services
from .models import Activity, Project

log = logging.getLogger(__name__)


def fail(message, status=400):
    return JsonResponse({"error": message}, status=status)


def endpoint(method):
    def wrap(view):
        @never_cache
        @wraps(view)
        def handle(request, *args, **kwargs):
            if not request.user.is_authenticated:
                return fail("Sign in again.", 401)
            if request.method != method:
                return fail("Invalid request method.", 405)
            if int(request.META.get("CONTENT_LENGTH") or 0) > 28 * 1024 * 1024:
                return fail("Upload a smaller file.", 413)
            try:
                return view(request, *args, **kwargs)
            except Project.DoesNotExist:
                return fail("Project not found.", 404)
            except ValidationError as exc:
                return fail(exc.messages[0])
            except json.JSONDecodeError:
                return fail("Invalid JSON.")
            except llm.LLMError as exc:
                log.warning("Generation failed for user %s: %s", request.user.pk, str(exc)[:300])
                if isinstance(exc, llm.LLMUserError):
                    return fail(str(exc), 502)
                reason = str(exc).split(":")[0]
                if re.fullmatch(r"Gemini returned HTTP [0-9]{3}", reason):
                    return fail(f"{reason}. Check the model, key and quota.", 502)
                return fail("The AI model could not complete this step. Retry or check your model settings.", 502)
            except Exception as exc:
                log.error("Project request failed: %s", type(exc).__name__)
                return fail("This step could not be completed. Your last saved version is unchanged.", 500)
        return handle
    return wrap


def owned(request, pk):
    return Project.objects.get(pk=pk, owner=request.user)


def record(project, action, index=None):
    Activity.objects.create(project=project, revision=project.revision, action=action, lead_index=index)


def result(project):
    setup = project.state["setup"]
    state = {**project.state, "setup": {k: v for k, v in setup.items() if k != "contacts"}}
    return JsonResponse({"id": project.id, "revision": project.revision, "demo": project.demo,
                         "name": project.name, "updated": project.updated, "state": state})


def allow_generation(user):
    services.require(llm.is_mock() or llm.api_key(), "Add an API key for at least one configured LLM provider and redeploy.")
    key = f"generation:{user.pk}"
    if not cache.add(key, 1, 60) and cache.incr(key) > 15:
        raise ValidationError("Too many requests. Wait one minute.")


@endpoint("GET")
def listing(request):
    rows = Project.objects.filter(owner=request.user).values("id", "name", "updated", "demo")
    return JsonResponse({"projects": list(rows), "demo": llm.is_mock(), "model": llm.model_name()})


@endpoint("GET")
def detail(request, pk):
    return result(owned(request, pk))


@endpoint("POST")
def create(request):
    allow_generation(request.user)
    state = services.analyze(request.POST, request.FILES)
    with transaction.atomic():
        project = Project.objects.create(owner=request.user, name=state["intake"]["company_name"],
                                         state=state, demo=llm.is_mock())
        record(project, "analysis")
    return result(project)


@endpoint("POST")
def change(request, pk, action):
    p = owned(request, pk)
    data = request.POST if action == "leads" else json.loads(request.body)
    services.require(isinstance(data, dict), "Invalid request.")
    if str(data.get("revision")) != str(p.revision):
        return fail("This project changed elsewhere. Reopen it before editing.", 409)
    if action not in ("strategy", "competitors", "leads", "review", "inputs"):
        return fail("Unknown action.", 404)
    if action not in ("review", "inputs"):
        services.require(p.demo == llm.is_mock(), "Start a new project to switch model modes.")
        allow_generation(request.user)
    state = p.state
    if action not in ("strategy", "inputs"):
        services.require("strategy" in state, "Generate your strategy first.")
    if action == "inputs":
        services.update_inputs(state, data)
    elif action == "strategy":
        services.strategy(state, data)
    elif action == "competitors":
        services.research(state)
    elif action == "leads":
        services.generate_drafts(state, data, request.FILES)
    else:
        services.review(state, data)
        action = "approved" if data["approved"] else "pending"
    # Compare-and-swap after generation, without locking the row during a model call.
    with transaction.atomic():
        updated = Project.objects.filter(pk=p.pk, owner=request.user, revision=p.revision).update(
            state=state, revision=p.revision+1, updated=timezone.now())
        if not updated:
            return fail("A newer revision exists. Reopen the project.", 409)
        p.refresh_from_db()
        record(p, action, data.get("index") if action in ("approved", "pending") else None)
    return result(p)


@endpoint("GET")
def download(request, pk, kind):
    project = owned(request, pk)
    s = project.state
    services.require("strategy" in s, "Generate the strategy first.")
    if kind == "report.pdf":
        response = HttpResponse(report.build_final_pdf(s, mock=project.demo), content_type="application/pdf")
    elif kind == "strategy.md":
        body = report.strategy_markdown(project.name, s["strategy"])
        response = HttpResponse(("DEMO DATA\n\n" if project.demo else "") + body, content_type="text/markdown")
    elif kind == "approved.json":
        approved = [d for d in s.get("drafts", []) if d["status"] == "approved" and d["sendable"]]
        services.require(approved, "Approve a sequence first.")
        response = JsonResponse({"demo": project.demo, "sender": s["sender"], "approved_sequences": approved})
    else:
        return fail("Unknown download.", 404)
    record(project, kind)
    response["Content-Disposition"] = f'attachment; filename="lighthouse-{kind}"'
    return response
