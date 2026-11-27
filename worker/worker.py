"""arq-Worker: genau ein Job gleichzeitig (eine GPU / Unified Memory)."""
from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from datetime import datetime, timezone

import redis.asyncio as aioredis
from arq.connections import RedisSettings
from sqlalchemy import update

from common import config
from common.catalog import load_catalog
from common.config import cancel_key, job_channel
from common.db import Base, Job, SessionLocal, engine
from worker.adapters.base import Cancelled
from worker.model_manager import ModelManager

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(message)s")
log = logging.getLogger("worker")


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _heartbeat(r: aioredis.Redis) -> None:
    while True:
        await r.set("worker:heartbeat", str(time.time()), ex=45)
        await asyncio.sleep(10)


async def startup(ctx: dict) -> None:
    load_catalog()
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    # Jobs, die beim letzten Absturz "running" waren, als gescheitert markieren
    async with SessionLocal() as s:
        await s.execute(
            update(Job).where(Job.status == "running").values(status="failed", error="Worker neu gestartet", finished_at=_now())
        )
        await s.commit()
    ctx["redis"] = aioredis.from_url(config.REDIS_URL, decode_responses=True)
    ctx["manager"] = ModelManager()
    ctx["hb"] = asyncio.create_task(_heartbeat(ctx["redis"]))


async def shutdown(ctx: dict) -> None:
    ctx["hb"].cancel()
    await ctx["redis"].aclose()


async def _set(job_id: str, r: aioredis.Redis, **fields) -> None:
    async with SessionLocal() as s:
        await s.execute(update(Job).where(Job.id == job_id).values(**fields))
        await s.commit()
    ev = {k: fields[k] for k in ("status", "progress", "message") if k in fields}
    if "status" in fields or "progress" in fields:
        ev.setdefault("status", "running")
        await r.publish(job_channel(job_id), json.dumps(ev))


async def run_job(ctx: dict, job_id: str) -> None:
    r: aioredis.Redis = ctx["redis"]
    manager: ModelManager = ctx["manager"]
    loop = asyncio.get_running_loop()

    async with SessionLocal() as s:
        job = await s.get(Job, job_id)
    if job is None or job.status != "queued":  # z.B. in der Queue abgebrochen
        return

    cfg = load_catalog()[job.model]
    await _set(job_id, r, status="running", started_at=_now(), progress=0.0, message="Modell wird geladen")
    t0 = time.monotonic()

    cancel_flag = threading.Event()

    async def watch_cancel():
        while True:
            if await r.get(cancel_key(job_id)):
                cancel_flag.set()
                return
            await asyncio.sleep(1)

    watcher = asyncio.create_task(watch_cancel())
    last = {"t": 0.0}

    def progress(frac: float, msg: str) -> None:  # laeuft im Worker-Thread
        if cancel_flag.is_set():
            raise Cancelled()
        now = time.monotonic()
        if now - last["t"] < 0.5 and frac < 1:
            return
        last["t"] = now
        asyncio.run_coroutine_threadsafe(_set(job_id, r, progress=round(frac, 3), message=msg[:200]), loop)

    def work():
        adapter = manager.get(cfg)
        progress(0.0, "Generiere")
        out_dir = config.OUTPUT_DIR / job.user_id
        out_dir.mkdir(parents=True, exist_ok=True)
        return adapter.generate(job.params, out_dir / job_id, progress)

    try:
        artifact = await asyncio.to_thread(work)
        await _set(
            job_id, r, status="succeeded", progress=1.0, message="fertig", params=job.params,
            asset_path=str(artifact.path), asset_mime=artifact.mime, finished_at=_now(),
            gpu_seconds=time.monotonic() - t0,
        )
    except Cancelled:
        await _set(job_id, r, status="cancelled", message="abgebrochen", finished_at=_now(), gpu_seconds=time.monotonic() - t0)
    except Exception as e:  # noqa: BLE001
        log.exception("job %s failed", job_id)
        await _set(job_id, r, status="failed", message="Fehler", error=f"{type(e).__name__}: {e}"[:2000],
                   finished_at=_now(), gpu_seconds=time.monotonic() - t0)
    finally:
        watcher.cancel()
        await r.delete(cancel_key(job_id))


class WorkerSettings:
    functions = [run_job]
    redis_settings = RedisSettings.from_dsn(config.REDIS_URL)
    on_startup = startup
    on_shutdown = shutdown
    max_jobs = 1
    job_timeout = 4 * 3600
    max_tries = 1
    keep_result = 0
