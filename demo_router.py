"""Demo-роутер: статичная UI-страница сценариев платформы, монтируется в langflow (/demo).

Файлы лежат в /app/demo (том или слой образа). Авторизации нет — страница только форма;
все вызовы API браузер делает с x-api-key, который вводит пользователь.
"""
import os

from fastapi import HTTPException
from fastapi.responses import FileResponse, PlainTextResponse
from fastapi.routing import APIRouter

DEMO_DIR = os.environ.get("DEMO_DIR", "/app/demo")


def register(app):
    api = APIRouter()

    @api.get("/")
    def index():
        p = os.path.join(DEMO_DIR, "index.html")
        if os.path.isfile(p):
            return FileResponse(p, media_type="text/html")
        return PlainTextResponse("demo page not found", status_code=404)

    @api.get("/{fname}")
    def static(fname: str):
        p = os.path.realpath(os.path.join(DEMO_DIR, fname))
        if not p.startswith(os.path.realpath(DEMO_DIR)) or not os.path.isfile(p):
            raise HTTPException(404)
        return FileResponse(p)

    app.mount("/demo", api)
