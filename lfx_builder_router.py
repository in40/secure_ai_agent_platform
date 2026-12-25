"""lfx-builder в образе: UI на /lfx-builder/, API на /lfx-builder-api/* (mount в langflow).

Бэкенд (backend.py) — тот же, что в виде отдельного сервиса на нашем хосте.
Для сборок контейнер должен быть запущен с:
  -v /var/run/docker.sock:/var/run/docker.sock
  -v /app/data/lfxb-jobs:/app/data/lfxb-jobs   (тот же путь на хосте — docker-демону виден контекст)
"""

from fastapi.responses import FileResponse


def register(app) -> None:
    from lfx_builder_ui.backend import app as lfxb_app

    app.mount("/lfx-builder-api", lfxb_app)

    @app.get("/lfx-builder", include_in_schema=False)
    @app.get("/lfx-builder/", include_in_schema=False)
    def _ui():
        return FileResponse("/app/lfx_builder_ui/index.html", headers={"Cache-Control": "no-store"})
