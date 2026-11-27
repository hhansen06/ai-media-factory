# Media Factory (DGX Spark)

REST-API + Web-UI für Bild-, Video-, Sprach- und Musik-Generierung. Alles läuft per `docker compose`.

```
Browser ─► Caddy ─► Gateway (FastAPI) ─► Postgres
                        │
                        └► Redis/arq ─► GPU-Worker (1 Job gleichzeitig, ModelManager mit LRU)
```

## Start auf der Spark

```bash
cp .env.example .env            # Passwörter/Keys setzen (openssl rand -hex 24)

# 0) GPU-Zugriff im NGC-Image prüfen (Tag ggf. anpassen)
docker run --rm --gpus all nvcr.io/nvidia/pytorch:25.10-py3 \
  python -c "import torch; print(torch.cuda.is_available(), torch.cuda.get_device_name())"

docker compose up -d --build    # echter GPU-Worker
# oder ohne GPU zum Testen von API/UI:
docker compose --profile dev up -d --build postgres redis gateway worker-dev frontend caddy
```

UI: `http://<spark>/` – Login mit einem API-Key. Swagger: `http://<spark>/docs`.
Der erste Key ist `ADMIN_API_KEY` aus `.env`. Weitere Nutzer:

```bash
curl -X POST http://localhost/v1/admin/users -H "X-API-Key: $ADMIN_API_KEY" \
  -H 'Content-Type: application/json' -d '{"name":"anna","daily_jobs_quota":50}'
```

Hinweis: Im Dev-Profil darf der GPU-`worker` nicht gleichzeitig laufen (beide würden Jobs ziehen) –
daher oben explizit die Services auflisten.

## API (Kurzfassung)
| | |
|---|---|
| `GET /v1/models` | Katalog inkl. Parameter-Schema |
| `POST /v1/jobs` `{model, params}` | Job anlegen → `202 {job_id}` |
| `GET /v1/jobs`, `GET /v1/jobs/{id}` | Liste / Status (`asset_url` ist 1 h signiert) |
| `GET /v1/jobs/{id}/events` | SSE-Fortschritt |
| `DELETE /v1/jobs/{id}` | Abbrechen |
| `GET /v1/me` | Nutzung & Quoten |
| `POST/GET /v1/admin/users` | Nutzerverwaltung (Admin) |

Auth: Header `X-API-Key` oder `Authorization: Bearer`.

## Neues Modell hinzufügen
1. Eintrag in `models.yaml` (Parameter-Schema → UI-Formular entsteht automatisch).
2. Adapter in `worker/adapters/` (`load/unload/generate`) und in `worker/adapters/__init__.py` registrieren.
3. `docker compose up -d --build worker`.

## Tests
- `pytest tests` – Parameter-Validierung (ohne Docker).
- `ADMIN_API_KEY=... ./scripts/smoke.sh` – End-to-End je Modalität gegen den laufenden Stack.

## Bekannte offene Punkte
- GPU-Adapter sind **noch nicht auf der Spark getestet** (sm_121/aarch64): Pipelines, Versionen in
  `worker/requirements-gpu.txt` und NGC-Tag nach dem ersten Lauf pinnen.
- Lizenzen: FLUX.1-schnell Apache-2.0; MusicGen-Gewichte CC-BY-NC (nicht kommerziell); LTX-Video/Kokoro vor Kundeneinsatz prüfen.
- Quoten zählen Jobs und GPU-Sekunden pro UTC-Tag; keine Prioritäten in der Queue (FIFO).
- Aufräumen alter Outputs (`data/outputs`) ist noch nicht automatisiert.
