"""STT-роутер внутри langflow-процесса: /stt/v1/audio/transcriptions (OpenAI-совместимо).

faster-whisper small int8, модель запечена в образ (STT_MODEL_PATH), ffmpeg не нужен
(decode идёт PyAV из зависимостей faster-whisper). Auth: STT_API_KEY через
Authorization: Bearer или x-api-key. Занято STT_CONCURRENCY транскрипций -> 503.
"""
from __future__ import annotations  # noqa: E402 — ниже аннотации маршрутов не используют локальные импорты

import asyncio
import logging
import os
import threading

from fastapi import Request

logger = logging.getLogger("stt_router")

MODEL_NAME = os.environ.get("STT_MODEL", "small")
MODEL_PATH = os.environ.get("STT_MODEL_PATH", "/app/stt-model")
COMPUTE_TYPE = os.environ.get("STT_COMPUTE", "int8")
CONCURRENCY = int(os.environ.get("STT_CONCURRENCY", "2"))
API_KEY = os.environ.get("STT_API_KEY", "")

_model = None
_model_lock = threading.Lock()
_sem: asyncio.Semaphore | None = None


def _load_model():
    global _model
    with _model_lock:
        if _model is None:
            from faster_whisper import WhisperModel

            logger.info("STT: loading model %s from %s", MODEL_NAME, MODEL_PATH)
            _model = WhisperModel(MODEL_NAME, device="cpu", compute_type=COMPUTE_TYPE,
                                  download_root=MODEL_PATH)
            logger.info("STT: model ready")
    return _model


def _auth_ok(request) -> bool:
    if not API_KEY:
        return False
    hdr = request.headers.get("authorization", "") or request.headers.get("x-api-key", "")
    token = hdr[7:] if hdr.lower().startswith("bearer ") else hdr
    return token.strip() == API_KEY


def register(app) -> None:
    """Mount /stt/* into the langflow FastAPI app; preload model in background."""
    global _sem
    from fastapi import FastAPI, Request  # noqa: F401  (типизация в closure)
    from fastapi.responses import JSONResponse

    _sem = asyncio.Semaphore(CONCURRENCY)

    @app.get("/stt/healthz")
    async def healthz():
        if _model is not None:
            return {"status": "ok"}
        return JSONResponse({"status": "loading"}, status_code=503)

    @app.get("/stt/v1/models")
    async def models(request: Request):
        if not _auth_ok(request):
            return JSONResponse({"detail": "invalid api key"}, status_code=401)
        return {"object": "list", "data": [
            {"id": MODEL_NAME, "object": "model", "owned_by": "stt-router"}]}

    @app.post("/stt/v1/audio/transcriptions")
    async def transcribe(request: Request):
        if not _auth_ok(request):
            return JSONResponse({"detail": "invalid api key"}, status_code=401)
        if _model is None:
            return JSONResponse({"detail": "model not ready"}, status_code=503)
        if _sem.locked():
            return JSONResponse({"detail": "busy, retry"}, status_code=503)
        form = await request.form()
        upload = form.get("file")
        if upload is None or not hasattr(upload, "read"):
            return JSONResponse({"detail": "file required"}, status_code=400)
        data = await upload.read()
        if len(data) > 15 * 1024 * 1024:
            return JSONResponse({"detail": "too large"}, status_code=413)
        language = (form.get("language") or "").strip() or None
        beam = int(form.get("beam_size") or 5)
        vad = str(form.get("vad_filter", "false")).lower() in ("1", "true", "yes")

        def _run():
            segments, info = _model.transcribe(
                __import__("io").BytesIO(data),
                language=language, beam_size=beam, vad_filter=vad)
            return "".join(s.text for s in segments).strip()

        async with _sem:
            try:
                text = await asyncio.to_thread(_run)
            except Exception as exc:  # noqa: BLE001
                logger.exception("STT transcribe failed")
                return JSONResponse({"detail": f"decode/transcribe error: {exc}"},
                                    status_code=400)
        return {"text": text, "usage": {"type": "duration", "seconds": 0}}

    if API_KEY:
        threading.Thread(target=_load_model, daemon=True).start()
        logger.info("STT router mounted (model preload started, concurrency=%s)", CONCURRENCY)
    else:
        logger.warning("STT router mounted but STT_API_KEY is not set — endpoints return 401")
