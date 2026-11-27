import hashlib
import hmac
import json
import secrets
import time
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import redis.asyncio as aioredis
from arq import create_pool
from arq.connections import RedisSettings
from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import func, select

from common import config
from common.catalog import ParamError, load_catalog, public_view, validate_params
from common.config import TERMINAL_STATES, cancel_key, job_channel
from common.db import Base, Job, SessionLocal, User, engine

ASSET_URL_TTL = 3600


def hash_key(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def sign_asset(job_id: str, exp: int) -> str:
    sig = hmac.new(config.SECRET_KEY.encode(), f"{job_id}.{exp}".encode(), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def verify_asset_token(job_id: str, token: str) -> bool:
    try:
        exp_s, _ = token.split(".", 1)
        exp = int(exp_s)
    except ValueError:
        return False
    return exp >= time.time() and hmac.compare_digest(sign_asset(job_id, exp), token)


@asynccontextmanager
async def lifespan(app: FastAPI):
    load_catalog()  # Fehler im models.yaml sofort beim Start sichtbar
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    if config.ADMIN_API_KEY:
        async with SessionLocal() as s:
            h = hash_key(config.ADMIN_API_KEY)
            if not (await s.execute(select(User).where(User.key_hash == h))).scalar_one_or_none():
                s.add(User(name="admin", key_hash=h, is_admin=True))
                await s.commit()
    app.state.queue = await create_pool(RedisSettings.from_dsn(config.REDIS_URL))
    app.state.redis = aioredis.from_url(config.REDIS_URL, decode_responses=True)
    yield
    await app.state.queue.aclose()
    await app.state.redis.aclose()


app = FastAPI(title="Media Factory", version="1.0", lifespan=lifespan)


# --- Auth ------------------------------------------------------------------
def _extract_key(request: Request) -> str | None:
    key = request.headers.get("x-api-key")
    if not key:
        auth = request.headers.get("authorization", "")
        if auth.lower().startswith("bearer "):
            key = auth[7:].strip()
    return key or None


async def _user_for_key(key: str | None) -> User | None:
    if not key:
        return None
    async with SessionLocal() as s:
        return (await s.execute(select(User).where(User.key_hash == hash_key(key)))).scalar_one_or_none()


async def current_user(request: Request) -> User:
    user = await _user_for_key(_extract_key(request))
    if not user:
        raise HTTPException(401, "API-Key fehlt oder ungueltig")
    return user


async def admin_user(user: User = Depends(current_user)) -> User:
    if not user.is_admin:
        raise HTTPException(403, "Admin erforderlich")
    return user


# --- Helpers ---------------------------------------------------------------
def job_dict(job: Job) -> dict[str, Any]:
    d: dict[str, Any] = {
        "id": job.id,
        "type": job.type,
        "model": job.model,
        "params": job.params,
        "status": job.status,
        "progress": job.progress,
        "message": job.message,
        "error": job.error,
        "gpu_seconds": round(job.gpu_seconds or 0, 1),
        "created_at": job.created_at,
        "started_at": job.started_at,
        "finished_at": job.finished_at,
        "asset_url": None,
        "asset_mime": job.asset_mime,
    }
    if job.status == "succeeded" and job.asset_path:
        d["asset_url"] = f"/v1/assets/{job.id}?token={sign_asset(job.id, int(time.time()) + ASSET_URL_TTL)}"
    return d


def _today_start() -> datetime:
    return datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)


async def _usage(s, user: User) -> dict[str, Any]:
    start = _today_start()
    jobs, gpu = (
        await s.execute(
            select(func.count(Job.id), func.coalesce(func.sum(Job.gpu_seconds), 0.0)).where(
                Job.user_id == user.id, Job.created_at >= start, Job.status != "cancelled"
            )
        )
    ).one()
    return {
        "jobs_today": jobs,
        "gpu_seconds_today": round(float(gpu), 1),
        "daily_jobs_quota": user.daily_jobs_quota if user.daily_jobs_quota is not None else config.DEFAULT_DAILY_JOBS,
        "daily_gpu_seconds_quota": user.daily_gpu_seconds_quota
        if user.daily_gpu_seconds_quota is not None
        else config.DEFAULT_DAILY_GPU_SECONDS,
    }


async def _get_own_job(s, job_id: str, user: User) -> Job:
    job = await s.get(Job, job_id)
    if not job or (job.user_id != user.id and not user.is_admin):
        raise HTTPException(404, "Job nicht gefunden")
    return job


# --- Schemas ---------------------------------------------------------------
class JobCreate(BaseModel):
    model: str
    params: dict[str, Any] = Field(default_factory=dict)


class UserCreate(BaseModel):
    name: str = Field(min_length=1, max_length=100)
    is_admin: bool = False
    daily_jobs_quota: int | None = None
    daily_gpu_seconds_quota: int | None = None


# --- Endpoints -------------------------------------------------------------
@app.get("/healthz")
async def healthz():
    return {"ok": True}


@app.get("/v1/models")
async def list_models(_: User = Depends(current_user)):
    return [public_view(m) for m in load_catalog().values()]


@app.get("/v1/me")
async def me(user: User = Depends(current_user)):
    async with SessionLocal() as s:
        return {"name": user.name, "is_admin": user.is_admin, **await _usage(s, user)}


@app.post("/v1/jobs", status_code=202)
async def create_job(body: JobCreate, user: User = Depends(current_user)):
    model = load_catalog().get(body.model)
    if not model:
        raise HTTPException(404, f"Unbekanntes Modell: {body.model}")
    try:
        params = validate_params(model["params"], body.params)
    except ParamError as e:
        raise HTTPException(422, str(e))

    async with SessionLocal() as s:
        usage = await _usage(s, user)
        if usage["jobs_today"] >= usage["daily_jobs_quota"]:
            raise HTTPException(429, "Tageslimit fuer Jobs erreicht")
        if usage["gpu_seconds_today"] >= usage["daily_gpu_seconds_quota"]:
            raise HTTPException(429, "Tageslimit fuer GPU-Zeit erreicht")
        job = Job(user_id=user.id, type=model["type"], model=model["id"], params=params)
        s.add(job)
        await s.commit()
        job_id = job.id

    await app.state.queue.enqueue_job("run_job", job_id, _job_id=job_id)
    return {"job_id": job_id, "status": "queued"}


@app.get("/v1/jobs")
async def list_jobs(limit: int = Query(50, ge=1, le=200), user: User = Depends(current_user)):
    async with SessionLocal() as s:
        rows = (
            await s.execute(select(Job).where(Job.user_id == user.id).order_by(Job.created_at.desc()).limit(limit))
        ).scalars()
        return [job_dict(j) for j in rows]


@app.get("/v1/jobs/{job_id}")
async def get_job(job_id: str, user: User = Depends(current_user)):
    async with SessionLocal() as s:
        return job_dict(await _get_own_job(s, job_id, user))


@app.get("/v1/jobs/{job_id}/events")
async def job_events(job_id: str, user: User = Depends(current_user)):
    """Server-Sent Events mit Status/Fortschritt bis zum Jobende."""
    async with SessionLocal() as s:
        initial = job_dict(await _get_own_job(s, job_id, user))

    async def gen():
        pubsub = app.state.redis.pubsub()
        await pubsub.subscribe(job_channel(job_id))
        try:
            state = {k: initial[k] for k in ("status", "progress", "message")}
            yield f"data: {json.dumps(state)}\n\n"
            if state["status"] in TERMINAL_STATES:
                return
            while True:
                msg = await pubsub.get_message(ignore_subscribe_messages=True, timeout=15)
                if msg is None:
                    yield ": keepalive\n\n"
                    continue
                yield f"data: {msg['data']}\n\n"
                if json.loads(msg["data"]).get("status") in TERMINAL_STATES:
                    return
        finally:
            await pubsub.unsubscribe(job_channel(job_id))
            await pubsub.aclose()

    return StreamingResponse(gen(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"})


@app.delete("/v1/jobs/{job_id}")
async def cancel_job(job_id: str, user: User = Depends(current_user)):
    async with SessionLocal() as s:
        job = await _get_own_job(s, job_id, user)
        if job.status in TERMINAL_STATES:
            return job_dict(job)
        if job.status == "queued":
            job.status = "cancelled"
            job.finished_at = datetime.now(timezone.utc)
            job.message = "abgebrochen"
            await s.commit()
            await app.state.redis.publish(job_channel(job_id), json.dumps({"status": "cancelled", "progress": job.progress, "message": job.message}))
        else:  # running: Worker bricht beim naechsten Fortschritts-Callback ab
            await app.state.redis.set(cancel_key(job_id), "1", ex=3600)
        return job_dict(job)


@app.get("/v1/assets/{job_id}")
async def get_asset(job_id: str, request: Request, token: str | None = None):
    authorized = bool(token and verify_asset_token(job_id, token))
    user = None if authorized else await _user_for_key(_extract_key(request))
    if not authorized and not user:
        raise HTTPException(401, "Token oder API-Key erforderlich")
    async with SessionLocal() as s:
        job = await s.get(Job, job_id)
        if not job or job.status != "succeeded" or not job.asset_path:
            raise HTTPException(404, "Asset nicht verfuegbar")
        if not authorized and job.user_id != user.id and not user.is_admin:
            raise HTTPException(404, "Asset nicht verfuegbar")
    path = Path(job.asset_path).resolve()
    if config.OUTPUT_DIR.resolve() not in path.parents or not path.is_file():
        raise HTTPException(404, "Asset nicht verfuegbar")
    return FileResponse(path, media_type=job.asset_mime or "application/octet-stream", filename=path.name)


# --- Admin -----------------------------------------------------------------
@app.post("/v1/admin/users", status_code=201)
async def create_user(body: UserCreate, _: User = Depends(admin_user)):
    api_key = "mf_" + secrets.token_urlsafe(32)
    async with SessionLocal() as s:
        if (await s.execute(select(User).where(User.name == body.name))).scalar_one_or_none():
            raise HTTPException(409, "Nutzername existiert bereits")
        s.add(
            User(
                name=body.name,
                key_hash=hash_key(api_key),
                is_admin=body.is_admin,
                daily_jobs_quota=body.daily_jobs_quota,
                daily_gpu_seconds_quota=body.daily_gpu_seconds_quota,
            )
        )
        await s.commit()
    return {"name": body.name, "api_key": api_key, "note": "Key wird nur jetzt angezeigt."}


@app.get("/v1/admin/users")
async def list_users(_: User = Depends(admin_user)):
    async with SessionLocal() as s:
        users = (await s.execute(select(User).order_by(User.created_at))).scalars().all()
        return [
            {
                "id": u.id,
                "name": u.name,
                "is_admin": u.is_admin,
                **await _usage(s, u),
            }
            for u in users
        ]
