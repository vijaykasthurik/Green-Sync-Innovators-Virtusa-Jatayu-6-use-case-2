# ruff: noqa: B008  (FastAPI dependency-injection defaults)
"""FastAPI application: auth, uploads, job control, read models, SSE, static SPA."""

from __future__ import annotations

import asyncio
import json
import logging
import shutil
import time
from contextlib import asynccontextmanager
from typing import Any
from urllib.parse import urlparse

from fastapi import Depends, FastAPI, File, Form, HTTPException, Query, Request, UploadFile
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from src.api import (
    a2a,
    admin,
    auth,
    decisions,
    issues,
    jobs,
    lifecycle,
    overview,
    policies,
    readmodels,
    reference,
    rule_drafts,
    rulebook,
    rules,
    schemas,
    studio,
    uploads,
    users_demo,
)
from src.api.auth import (
    CSRF_COOKIE,
    LIMITER,
    SESSION_COOKIE,
    SessionCtx,
    current_session,
    require,
    user_names,
)
from src.api.config import get_settings
from src.api.logs import setup_logging
from src.api.storage import RunPaths, data_path

log = logging.getLogger("api")

CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; font-src 'self'; connect-src 'self'; "
    "worker-src 'self' blob:; object-src 'none'; base-uri 'none'; form-action 'self'; "
    "frame-ancestors 'none'"
)


@asynccontextmanager
async def lifespan(_: FastAPI):
    setup_logging()
    jobs.ensure_dirs()
    uploads.warm_pool()
    from src.issues import IssueStore, set_default_store
    from src.users import seed_demo_users

    data_dir = get_settings().data_dir
    seed_demo_users(data_dir / "demo_users.db")
    issue_store = IssueStore(data_dir / "issues.db", data_dir / "issues_chain.jsonl")
    set_default_store(issue_store)
    issues.set_rollback_caller(lifecycle.rollback_for_issue)
    if get_settings().run_supervisor:
        jobs.SUPERVISOR.start()
    try:
        yield
    finally:
        jobs.SUPERVISOR.stop()
        issues.set_rollback_caller(None)
        set_default_store(None)
        issue_store.close()


def _action(
    user: auth.User | None,
    action: str,
    detail: str = "",
    run_id: str | None = None,
    user_id: str | None = None,
) -> None:
    readmodels.actions_log().append(
        {
            "ts": jobs.now_iso(),
            "user_id": user.id if user else (user_id or "anonymous"),
            "user_name": user.name if user else (user_id or "anonymous"),
            "action": action,
            "detail": detail[:500],
            "run_id": run_id,
        }
    )
    log.info(
        "user action",
        extra={"user_id": user.id if user else user_id, "run_id": run_id, "action": action},
    )


def _job_or_404(run_id: str) -> dict[str, Any]:
    job = jobs.load_job(run_id)
    if job is None:
        raise HTTPException(
            404, detail={"code": "not_found", "message": "This check does not exist."}
        )
    return job


def _not_ready(job: dict[str, Any]) -> HTTPException:
    if job["status"] in ("failed", "cancelled"):
        return HTTPException(
            409,
            detail={
                "code": "no_results",
                "message": "This check stopped before results were produced.",
            },
        )
    return HTTPException(409, detail={"code": "not_ready", "message": "Results are not ready yet."})


def create_app() -> FastAPI:
    import os

    s = get_settings()
    raw_workers = os.environ.get("WEB_CONCURRENCY") or os.environ.get("UVICORN_WORKERS") or "1"
    try:
        workers = int(str(raw_workers).strip() or "1")
    except ValueError:
        workers = 1
    if workers > 1 and not s.session_secret.strip():
        raise RuntimeError(
            "API_SESSION_SECRET must be set when running with more than 1 worker "
            "(WEB_CONCURRENCY / UVICORN_WORKERS > 1); otherwise each worker generates "
            "a different session HMAC key and rejects sessions from other workers."
        )
    app = FastAPI(
        title="Circular Check API",
        version="1.0.0",
        lifespan=lifespan,
        docs_url=None,
        redoc_url=None,
        openapi_url="/api/openapi.json",
    )

    if s.allowed_origins.strip():
        app.add_middleware(
            CORSMiddleware,
            allow_origins=[o.strip() for o in s.allowed_origins.split(",") if o.strip()],
            allow_credentials=True,
            allow_methods=["GET", "POST", "PATCH"],
            allow_headers=["content-type", auth.CSRF_HEADER, "last-event-id"],
        )

    # Compresses JSON and the SPA's assets; Starlette skips text/event-stream so SSE still streams.
    app.add_middleware(GZipMiddleware, minimum_size=1024)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        t0 = time.perf_counter()
        response = await call_next(request)
        response.headers["Content-Security-Policy"] = CSP
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin"
        response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
        if s.secure_cookies:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        if request.url.path.startswith("/assets/"):
            response.headers.setdefault("Cache-Control", "public, max-age=31536000, immutable")
        if request.url.path.startswith("/api/"):
            response.headers.setdefault("Cache-Control", "no-store")
            log.info(
                "request",
                extra={
                    "method": request.method,
                    "path": request.url.path,
                    "status": response.status_code,
                    "ms": round((time.perf_counter() - t0) * 1000, 1),
                    "user_id": getattr(request.state, "user_id", None),
                },
            )
        return response

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        detail = (
            exc.detail
            if isinstance(exc.detail, dict)
            else {
                "code": "error",
                "message": str(exc.detail) if exc.status_code < 500 else "Something went wrong.",
            }
        )
        if exc.status_code == 404 and detail.get("code") == "error":
            detail = {"code": "not_found", "message": "Not found."}
        return JSONResponse(
            status_code=exc.status_code, content=detail, headers=getattr(exc, "headers", None)
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request: Request, exc: RequestValidationError):
        errs = [
            {
                "loc": ".".join(str(x) for x in err.get("loc", ())),
                "msg": err.get("msg"),
                "type": err.get("type"),
            }
            for err in exc.errors()
        ]
        log.warning("validation error %s %s: %s", request.method, request.url.path, errs)
        return JSONResponse(
            status_code=422,
            content={"code": "invalid", "message": "Some of the information sent was not valid."},
        )

    @app.exception_handler(Exception)
    async def unhandled(_: Request, exc: Exception):
        log.exception("unhandled error")
        return JSONResponse(
            status_code=500,
            content={
                "code": "internal",
                "message": "Something went wrong on our side. Please try again.",
            },
        )

    # ------------------------------------------------------------------ auth

    def _set_cookies(resp: Response, sid: str, csrf: str) -> None:
        ttl = s.session_ttl_minutes * 60
        resp.set_cookie(
            SESSION_COOKIE,
            sid,
            max_age=ttl,
            httponly=True,
            secure=s.secure_cookies,
            samesite="strict",
            path="/",
        )
        resp.set_cookie(
            CSRF_COOKIE,
            csrf,
            max_age=ttl,
            httponly=False,
            secure=s.secure_cookies,
            samesite="strict",
            path="/",
        )

    def _same_origin(request: Request) -> bool:
        origin = request.headers.get("origin")
        if not origin:
            return True
        allowed = {o.strip() for o in s.allowed_origins.split(",") if o.strip()}
        if origin in allowed:
            return True
        host = request.headers.get("host", "")
        return urlparse(origin).netloc == host

    @app.post(
        "/api/auth/login",
        response_model=schemas.SessionOut,
        responses={401: {"model": schemas.Problem}, 429: {"model": schemas.Problem}},
    )
    def login(body: schemas.LoginIn, request: Request, response: Response):
        ip = request.client.host if request.client else "?"
        if not _same_origin(request):
            raise HTTPException(403, detail={"code": "origin", "message": "Sign-in refused."})
        if not (
            LIMITER.check(f"login-ip:{ip}", s.login_rate_per_minute)
            and LIMITER.check(f"login-email:{body.email.lower()}", s.login_rate_per_minute)
        ):
            raise HTTPException(
                429,
                detail={
                    "code": "rate_limited",
                    "message": "Too many sign-in attempts. Wait a minute and try again.",
                },
            )
        user = auth.PROVIDER.authenticate(body.email, body.password)
        if user is None:
            _action(None, "login_failed", f"email={body.email[:80]}", user_id=body.email[:80])
            raise HTTPException(
                401,
                detail={
                    "code": "bad_credentials",
                    "message": "That e-mail and password do not match.",
                },
            )
        sid, csrf = auth.create_session(user)
        _set_cookies(response, sid, csrf)
        _action(user, "login")
        return schemas.SessionOut(user=schemas.UserOut(**user.__dict__), csrf=csrf)

    @app.post("/api/auth/logout", status_code=204)
    def logout(request: Request, ctx: SessionCtx = Depends(current_session)):
        auth.drop_session(request.cookies.get(SESSION_COOKIE))
        _action(ctx.user, "logout")
        resp = Response(status_code=204)
        resp.delete_cookie(SESSION_COOKIE, path="/")
        resp.delete_cookie(CSRF_COOKIE, path="/")
        return resp

    @app.get("/api/auth/me", response_model=schemas.SessionOut)
    def me(ctx: SessionCtx = Depends(current_session)):
        return schemas.SessionOut(user=schemas.UserOut(**ctx.user.__dict__), csrf=ctx.csrf)

    @app.get("/api/auth/session", response_model=schemas.SessionState)
    def session_state(request: Request):
        """Signed-in state without a 401, so the sign-in page loads with a clean console."""
        try:
            ctx = current_session(request)
        except HTTPException:
            return schemas.SessionState(user=None, csrf=None)
        return schemas.SessionState(user=schemas.UserOut(**ctx.user.__dict__), csrf=ctx.csrf)

    # ------------------------------------------------------------------ uploads & runs

    def _upload_out(meta: dict[str, Any]) -> schemas.UploadOut:
        dup = None
        for j in jobs.list_jobs():
            if j.get("sha256") == meta["sha256"] and j["status"] not in ("failed", "cancelled"):
                dup = schemas.RunRef(
                    run_id=j["run_id"],
                    display_name=j.get("display_name", ""),
                    created_at=j["created_at"],
                    status=j["status"],
                )
                break
        return schemas.UploadOut(
            token=meta["token"],
            sha256=meta["sha256"],
            display_name=meta["display_name"],
            size_bytes=meta["size_bytes"],
            pages=meta["pages"],
            classified=meta["classified"],
            counts=schemas.PageCounts(**meta["counts"]),
            classify_done=meta["classify_done"],
            classify_error=meta.get("classify_error"),
            duplicate_of=dup,
            stored_policy=policies.find_stored(meta["sha256"]),
        )

    async def _read_upload(file: UploadFile) -> bytes:
        limit = s.max_upload_mb * 1024 * 1024
        body = await file.read(limit + 1)
        if len(body) > limit:
            raise HTTPException(
                413,
                detail={
                    "code": "too_large",
                    "message": f"The file is larger than {s.max_upload_mb} MB.",
                },
            )
        return body

    @app.post(
        "/api/uploads",
        response_model=schemas.UploadOut,
        responses={413: {"model": schemas.Problem}, 422: {"model": schemas.Problem}},
    )
    async def stage_upload(
        file: UploadFile = File(...), ctx: SessionCtx = Depends(require("analyst"))
    ):
        if not LIMITER.check(f"upload:{ctx.user.id}", s.upload_rate_per_minute):
            raise HTTPException(
                429,
                detail={
                    "code": "rate_limited",
                    "message": "Too many uploads. Wait a minute and try again.",
                },
            )
        body = await _read_upload(file)
        name = (file.filename or "circular.pdf").replace("\\", "/").rsplit("/", 1)[-1]
        try:
            meta = await asyncio.to_thread(uploads.inspect_and_stage, body, name, ctx.user.id)
        except uploads.UploadRejected as exc:
            _action(ctx.user, "upload_rejected", f"{name}: {exc.code}")
            raise HTTPException(
                exc.status, detail={"code": exc.code, "message": exc.message}
            ) from exc
        _action(ctx.user, "upload", f"{name} ({meta['pages']} pages)")
        return _upload_out(meta)

    @app.post(
        "/api/uploads/from-url",
        response_model=schemas.UploadOut,
        responses={422: {"model": schemas.Problem}},
    )
    async def stage_upload_from_url(
        payload: dict[str, Any], ctx: SessionCtx = Depends(require("analyst"))
    ):
        from src.api import url_fetch

        if not LIMITER.check(f"upload:{ctx.user.id}", s.upload_rate_per_minute):
            raise HTTPException(
                429,
                detail={
                    "code": "rate_limited",
                    "message": "Too many uploads. Wait a minute and try again.",
                },
            )
        url = str(payload.get("url") or "").strip()
        if not url:
            raise HTTPException(
                422, detail={"code": "missing_url", "message": "Enter an https:// PDF URL."}
            )
        try:
            fetched = await asyncio.to_thread(url_fetch.fetch_public_pdf, url)
        except url_fetch.UrlFetchError as exc:
            _action(ctx.user, "upload_url_rejected", f"{url[:120]}: {exc}")
            raise HTTPException(
                422, detail={"code": "url_fetch_failed", "message": str(exc)}
            ) from exc
        try:
            meta = await asyncio.to_thread(
                uploads.inspect_and_stage, fetched.data, fetched.filename, ctx.user.id
            )
        except uploads.UploadRejected as exc:
            _action(ctx.user, "upload_rejected", f"{fetched.filename}: {exc.code}")
            raise HTTPException(
                exc.status, detail={"code": exc.code, "message": exc.message}
            ) from exc
        _action(ctx.user, "upload_url", f"{fetched.filename} ({meta['pages']} pages)")
        return _upload_out(meta)

    @app.get("/api/uploads/{token}", response_model=schemas.UploadOut)
    def get_upload(token: str, ctx: SessionCtx = Depends(require("analyst"))):
        try:
            return _upload_out(uploads.get_staged(token, ctx.user.id))
        except uploads.UploadRejected as exc:
            raise HTTPException(
                exc.status, detail={"code": exc.code, "message": exc.message}
            ) from exc

    @app.post(
        "/api/runs",
        response_model=schemas.RunSummary,
        status_code=201,
        responses={409: {"model": schemas.Problem}, 422: {"model": schemas.Problem}},
    )
    async def start_run(
        file: UploadFile | None = File(None),
        upload_token: str | None = Form(None),
        allow_duplicate: bool = Form(False),
        policy_sha256: str | None = Form(None, max_length=64),
        policy_token: str | None = Form(None, max_length=64),
        ctx: SessionCtx = Depends(require("analyst")),
    ):
        if file is not None:
            if not LIMITER.check(f"upload:{ctx.user.id}", s.upload_rate_per_minute):
                raise HTTPException(
                    429,
                    detail={
                        "code": "rate_limited",
                        "message": "Too many uploads. Wait a minute and try again.",
                    },
                )
            body = await _read_upload(file)
            name = (file.filename or "circular.pdf").replace("\\", "/").rsplit("/", 1)[-1]
            try:
                meta = await asyncio.to_thread(uploads.inspect_and_stage, body, name, ctx.user.id)
            except uploads.UploadRejected as exc:
                raise HTTPException(
                    exc.status, detail={"code": exc.code, "message": exc.message}
                ) from exc
            upload_token = meta["token"]
        if not upload_token:
            raise HTTPException(422, detail={"code": "no_file", "message": "Add a circular first."})
        try:
            meta = uploads.get_staged(upload_token, ctx.user.id)
        except uploads.UploadRejected as exc:
            raise HTTPException(
                exc.status, detail={"code": exc.code, "message": exc.message}
            ) from exc
        dup = _upload_out(meta).duplicate_of
        if dup and not allow_duplicate:
            raise HTTPException(
                409,
                detail={
                    "code": "duplicate",
                    "message": "This exact file was already checked. Open the earlier result or check it again.",  # noqa: E501 (user-facing sentence)
                    "run_id": dup.run_id,
                },
            )

        choice = policy_sha256
        try:
            if policy_token:
                raise HTTPException(
                    403,
                    detail={
                        "code": "policy_upload_admin_only",
                        "message": "Only an admin can upload bank policies.",
                    },
                )
            elif choice is None:
                active = reference.all_active_policies()
                if len(active) > 1:
                    raise HTTPException(
                        422,
                        detail={
                            "code": "policy_choice_required",
                            "message": (
                                f"{len(active)} bank policies are active. "
                                "Choose one bank policy to compare against."
                            ),
                        },
                    )
            elif choice != reference.NO_POLICY:
                chosen = policies.find_stored(choice)
                if chosen is None or chosen.status == "withdrawn":
                    raise uploads.UploadRejected(
                        "policy_unavailable", "The chosen policy is no longer available."
                    )
                choice = chosen.sha256
        except uploads.UploadRejected as exc:
            raise HTTPException(
                exc.status, detail={"code": exc.code, "message": exc.message}
            ) from exc
        snap = reference.snapshot_for_run(choice=choice)
        run_id = jobs.new_run_id()
        paths = RunPaths(run_id)
        paths.root.mkdir(parents=True, exist_ok=True)
        uploads.consume_staged(upload_token, ctx.user.id, paths.upload)
        job = {
            "run_id": run_id,
            "owner": jobs.owner_id(),
            "display_name": meta["display_name"],
            "sha256": meta["sha256"],
            "size_bytes": meta["size_bytes"],
            "pages": meta["pages"],
            "page_counts": meta["counts"] if meta.get("classify_done") else {},
            "created_by": ctx.user.id,
            "created_by_name": ctx.user.name,
            "created_at": jobs.now_iso(),
            "queued_at": jobs.now_iso(),
            "status": "queued",
            "owner_instance": jobs.instance_id(),
            "owner_root": str(jobs.REPO_ROOT),
            "reference": snap,
            "policy_choice": choice,  # None: nobody chose, so the active policy is used
            "worker_config": reference.worker_config(snap),
            "events_seq": 0,
            "audit_cursor": 0,
            "trace_id": None,
            "error": None,
        }
        jobs.add_lifecycle(
            job,
            "run_queued",
            "Waiting to start",
            "info",
            {
                "policy_included": snap["policy_included"],
                "policy_reason": snap["policy_reason"],
                "rules_included": snap["rules_included"],
                "rules_reason": snap["rules_reason"],
                "pages": meta["pages"],
            },
        )
        jobs.save_job(job)
        _action(ctx.user, "start_check", meta["display_name"], run_id=run_id)
        return readmodels.run_summary(job, ctx.user, user_names())

    @app.get("/api/runs", response_model=schemas.RunList)
    def list_runs(
        page: int = Query(1, ge=1),
        page_size: int = Query(20, ge=1, le=100),
        status: str | None = Query(None, max_length=20),
        q: str | None = Query(None, max_length=200),
        needs_review: bool = False,
        ctx: SessionCtx = Depends(current_session),
    ):
        names = user_names()
        items = readmodels.list_run_summaries(ctx.user, names, status=status, q=q)
        if needs_review:
            items = [i for i in items if i.counts and i.counts.needs_review > 0]
        total = len(items)
        start = (page - 1) * page_size
        return schemas.RunList(
            items=items[start : start + page_size], total=total, page=page, page_size=page_size
        )

    @app.get("/api/runs/{run_id}", response_model=schemas.RunSummary)
    def get_run(run_id: str, ctx: SessionCtx = Depends(current_session)):
        items = readmodels.list_run_summaries(ctx.user, user_names(), run_id=run_id)
        if not items:
            raise HTTPException(404, detail={"code": "not_found", "message": "Run not found."})
        return items[0]

    @app.post("/api/runs/{run_id}/cancel", response_model=schemas.RunSummary)
    def cancel_run(run_id: str, ctx: SessionCtx = Depends(require("analyst"))):
        _job_or_404(run_id)
        job = jobs.request_cancel(run_id, ctx.user.id)
        _action(ctx.user, "cancel", "", run_id=run_id)
        return readmodels.run_summary(job, ctx.user, user_names())

    @app.get(
        "/api/runs/{run_id}/events",
        response_class=StreamingResponse,
        responses={200: {"content": {"text/event-stream": {}}}},
    )
    async def run_events(
        run_id: str,
        request: Request,
        after: int = Query(0, ge=0),
        ctx: SessionCtx = Depends(current_session),
    ):
        _job_or_404(run_id)
        last = request.headers.get("last-event-id")
        start = int(last) if last and last.isdigit() else after

        async def gen():
            sent = start
            last_ping = time.time()
            yield "retry: 2000\n\n"
            while True:
                if await request.is_disconnected():
                    return
                new_events = jobs.read_events(run_id, after=sent)
                for ev in new_events:
                    seq = int(ev.get("seq", 0))
                    if seq <= sent:
                        continue
                    sent = seq
                    yield f"id: {seq}\nevent: ui\ndata: {json.dumps(ev, separators=(',', ':'))}\n\n"  # noqa: E501 (user-facing sentence)
                if not new_events:
                    job = jobs.load_job(run_id) or {}
                    if job.get("status") in jobs.TERMINAL and sent >= int(job.get("events_seq", 0)):
                        yield f"event: end\ndata: {json.dumps({'status': job.get('status')})}\n\n"
                        return
                    if time.time() - last_ping > 15:
                        last_ping = time.time()
                        yield ": ping\n\n"
                    await asyncio.sleep(0.4)

        return StreamingResponse(
            gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/runs/{run_id}/events/log", response_model=list[schemas.UiEvent])
    def run_events_log(
        run_id: str,
        after: int = Query(0, ge=0),
        ctx: SessionCtx = Depends(current_session),
    ):
        """Same normalised events as the SSE stream, as JSON (fallback when SSE is blocked)."""
        _job_or_404(run_id)
        return jobs.read_events(run_id, after)

    @app.get("/api/runs/{run_id}/pages", response_model=schemas.PagesOut)
    def run_pages(run_id: str, ctx: SessionCtx = Depends(current_session)):
        return readmodels.pages(_job_or_404(run_id))

    @app.get("/api/runs/{run_id}/requirements", response_model=schemas.RequirementList)
    def run_requirements(run_id: str, ctx: SessionCtx = Depends(current_session)):
        job = _job_or_404(run_id)
        out = readmodels.requirements(run_id) if job["status"] == "succeeded" else None
        if out is None:
            raise _not_ready(job)
        return out

    @app.get("/api/runs/{run_id}/requirements/{rid}", response_model=schemas.RequirementDetail)
    def run_requirement(run_id: str, rid: str, ctx: SessionCtx = Depends(current_session)):
        job = _job_or_404(run_id)
        if job["status"] != "succeeded":
            raise _not_ready(job)
        out = readmodels.requirement_detail(run_id, rid)
        if out is None:
            raise HTTPException(
                404, detail={"code": "not_found", "message": "Requirement not found."}
            )
        return out

    @app.get("/api/runs/{run_id}/comparisons", response_model=schemas.ComparisonsOut)
    def run_comparisons(run_id: str, ctx: SessionCtx = Depends(current_session)):
        job = _job_or_404(run_id)
        out = readmodels.comparisons(run_id, job) if job["status"] == "succeeded" else None
        if out is None:
            raise _not_ready(job)
        return out

    @app.get("/api/runs/{run_id}/changes", response_model=schemas.ChangesOut)
    def run_changes(run_id: str, ctx: SessionCtx = Depends(current_session)):
        job = _job_or_404(run_id)
        out = readmodels.changes(run_id, job, ctx.user) if job["status"] == "succeeded" else None
        if out is None:
            raise _not_ready(job)
        return out

    @app.post(
        "/api/runs/{run_id}/changes/{change_id}/decision",
        response_model=schemas.DecisionRecord,
        responses={403: {"model": schemas.Problem}, 409: {"model": schemas.Problem}},
    )
    def decide(
        run_id: str,
        change_id: str,
        body: schemas.DecisionIn,
        ctx: SessionCtx = Depends(current_session),
    ):
        job = _job_or_404(run_id)
        rec = decisions.decide(job, change_id, body, ctx.user)
        _action(
            ctx.user,
            "decision",
            f"{change_id}: {rec.decision}" + (f" — {body.note[:200]}" if body.note else ""),
            run_id=run_id,
        )
        return rec

    @app.get(
        "/api/runs/{run_id}/changes/{change_id}/draft", response_model=schemas.RuleDraftOut
    )
    def get_rule_draft(
        run_id: str, change_id: str, ctx: SessionCtx = Depends(current_session)
    ):
        return rule_drafts.propose(_job_or_404(run_id), change_id, user=ctx.user)

    @app.post(
        "/api/runs/{run_id}/changes/{change_id}/draft",
        status_code=201,
        response_model=schemas.RuleDraftOut,
        responses={403: {"model": schemas.Problem}, 409: {"model": schemas.Problem}},
    )
    def create_rule_draft(
        run_id: str,
        change_id: str,
        body: schemas.RuleDraftConfirmIn,
        ctx: SessionCtx = Depends(require("analyst")),
    ):
        out = rule_drafts.confirm(_job_or_404(run_id), change_id, body, ctx.user)
        _action(
            ctx.user,
            "create_rule_draft",
            f"{change_id}: {out.rule_id} v{out.version} from {out.finding_id}",
            run_id=run_id,
        )
        return out

    @app.get("/api/runs/{run_id}/audit", response_model=schemas.AuditOut)
    def run_audit(run_id: str, ctx: SessionCtx = Depends(current_session)):
        _job_or_404(run_id)
        return readmodels.audit(run_id)

    @app.get(
        "/api/runs/{run_id}/document",
        response_class=FileResponse,
        responses={200: {"content": {"application/pdf": {}}}},
    )
    def run_document(run_id: str, ctx: SessionCtx = Depends(current_session)):
        _job_or_404(run_id)
        p = RunPaths(run_id).upload
        if not p.is_file():
            raise HTTPException(404, detail={"code": "not_found", "message": "Document not found."})
        return FileResponse(
            p,
            media_type="application/pdf",
            headers={
                "Content-Disposition": 'inline; filename="circular.pdf"',
                "Cache-Control": "private, max-age=300",
            },
        )

    @app.get("/api/reference", response_model=schemas.ReferenceOut)
    def get_reference(ctx: SessionCtx = Depends(current_session)):
        return reference.reference(jobs.list_jobs())

    @app.get("/api/health", response_model=schemas.HealthOut)
    def health():
        writable = True
        try:
            probe = data_path(".health")
            probe.write_text(str(time.time()), encoding="utf-8")
            probe.unlink()
        except OSError:
            writable = False
        js = jobs.list_jobs()
        alive = jobs.supervisor_alive()
        out = schemas.HealthOut(
            ok=writable and alive,
            storage_writable=writable,
            worker_supervisor_alive=alive,
            queued=sum(j["status"] == "queued" for j in js),
            running=sum(j["status"] in jobs.ACTIVE for j in js),
        )
        return JSONResponse(out.model_dump(), status_code=200 if out.ok else 503)

    app.include_router(studio.router)
    app.include_router(policies.router)
    app.include_router(policies.analysis_router)
    app.include_router(rules.router)
    app.include_router(lifecycle.router)
    app.include_router(rulebook.router)
    app.include_router(admin.router)
    app.include_router(overview.router)
    app.include_router(users_demo.router)
    app.include_router(issues.router)
    app.include_router(a2a.router)

    # ------------------------------------------------------------------ SPA

    dist = s.web_dist
    if dist.is_dir() and (dist / "index.html").is_file():
        index = (dist / "index.html").resolve()

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(404)
            target = (dist / full_path).resolve()
            if full_path and target.is_file() and dist.resolve() in target.parents:
                cache = (
                    "public, max-age=31536000, immutable"
                    if "/assets/" in f"/{full_path}"
                    else "no-cache"
                )
                return FileResponse(target, headers={"Cache-Control": cache})
            return FileResponse(index, headers={"Cache-Control": "no-cache"})

    return app


def cleanup_run_dir(run_id: str) -> None:  # used by tests
    shutil.rmtree(RunPaths(run_id).root, ignore_errors=True)


app = create_app()


def main() -> None:
    import os
    from pathlib import Path

    import uvicorn
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parents[2] / ".env", override=False)

    port = int(os.environ.get("PORT") or os.environ.get("API_PORT") or "8000")
    uvicorn.run(
        "src.api.app:app",
        host=os.environ.get("API_HOST", "127.0.0.1"),
        port=port,
        log_config=None,
        timeout_graceful_shutdown=3,
    )


if __name__ == "__main__":
    main()
