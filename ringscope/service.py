"""Local-only review UI. Uploaded material is processed in memory."""

from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from functools import lru_cache
from pathlib import Path
from threading import BoundedSemaphore

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.trustedhost import TrustedHostMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from .media import MAX_BYTES, read_media
from .models.detector import Inspector
from .pipeline import inspect
from .settings import HOME

SITE = Path(__file__).parent / "web"
SAMPLES = {"line": "line.mp4", "stress": "stress.mp4", "glare": "glare.mp4", "image": "scratch.png"}
gate = BoundedSemaphore(1)


@lru_cache(maxsize=1)
def model() -> Inspector:
    return Inspector()


def analyze(raw: bytes) -> dict:
    if not gate.acquire(blocking=False):
        raise HTTPException(status_code=429, detail="Die Prüflinie ist gerade belegt.")
    try:
        return inspect(raw, model())
    except ValueError as exc:
        raise HTTPException(
            status_code=422,
            detail="Keine auswertbare Aufnahme. Format, Ringgeometrie und Größe prüfen.",
        ) from exc
    finally:
        gate.release()


def comparisons() -> dict:
    return {
        name: json.loads(Path("benchmarks", name, "summary.json").read_bytes())
        for name in ("base", "augmented")
    }


@asynccontextmanager
async def startup(app: FastAPI):
    model()
    yield


app = FastAPI(title="RingScope Vision", version="1.0", docs_url=None, redoc_url=None, lifespan=startup)
app.add_middleware(TrustedHostMiddleware, allowed_hosts=["localhost", "127.0.0.1", "testserver"])


@app.middleware("http")
async def protections(request: Request, call_next):
    response = await call_next(request)
    response.headers["Cache-Control"] = "no-store"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'; object-src 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response


@app.get("/healthz")
def health() -> dict:
    return {"ok": True, "model": model().version, "device": "cpu"}


@app.get("/api/comparison")
def comparison() -> dict:
    return comparisons()


@app.get("/api/demo/{key}")
def demo(key: str) -> dict:
    if key not in SAMPLES:
        raise HTTPException(status_code=404, detail="Unbekanntes Beispiel.")
    return analyze(read_media(HOME / "media" / SAMPLES[key]))


@app.post(
    "/api/inspect",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"application/octet-stream": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def upload(request: Request) -> dict:
    if request.headers.get("sec-fetch-site") == "cross-site":
        raise HTTPException(status_code=403, detail="Fremder Ursprung")
    if request.headers.get("content-type") != "application/octet-stream":
        raise HTTPException(status_code=415, detail="Binärdatei erforderlich")
    announced = request.headers.get("content-length", "")
    if not announced.isdigit() or len(announced) > 8 or int(announced) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="Maximal 25 MiB")
    payload = bytearray()
    async for chunk in request.stream():
        if len(payload) + len(chunk) > MAX_BYTES:
            raise HTTPException(status_code=413, detail="Datei zu groß")
        payload.extend(chunk)
    return await asyncio.to_thread(analyze, bytes(payload))


@app.get("/", include_in_schema=False)
def root() -> FileResponse:
    return FileResponse(SITE / "index.html")


app.mount("/ui", StaticFiles(directory=SITE), name="ui")


def save_offline(file: Path) -> None:
    bundle = {"metrics": comparisons()}
    for key, name in SAMPLES.items():
        bundle[key] = analyze(read_media(HOME / "media" / name))
    render_static(file, bundle)


def render_static(file: Path, bundle: dict) -> None:
    data = json.dumps(bundle, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    html = (SITE / "index.html").read_text(encoding="utf-8")
    css = (SITE / "style.css").read_text(encoding="utf-8")
    js = (SITE / "desk.js").read_text(encoding="utf-8")
    html = html.replace('<link rel="stylesheet" href="/ui/style.css">', f"<style>{css}</style>")
    html = html.replace(
        '<script src="/ui/desk.js"></script>',
        f"<script>window.BUNDLE={data};</script><script>{js}</script>",
    )
    file.write_text(html, encoding="utf-8")
