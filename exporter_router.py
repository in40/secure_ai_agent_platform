"""Exporter: экспорт flow + кастомных компонентов в образ lfx через Sfera runProject.

Монтируется в langflow-FastAPI: /api/v1/exporter/flows/{flow_id}/preview|export.
Сборку/push выполняет job exportFlow на Sfera/Jenkins — в поде никаких docker-вызовов.

Env:
  EXPORTER_ENABLED=true          — включить модуль (иначе 503)
  SFERA__URL=https://.../api/v1/projects/<uuid>/run   — полный URL запуска exportFlow
  SFERA__LOGIN_URL=https://api.sfera.inno.local/api/auth/login  — логин ТУЗ для access_token
  SFERA__USERNAME / SFERA__PASSWORD — креды сервисного аккаунта ТУЗ (только env/Secret)
  SFERA__TOKEN=<bearer>          — DEPRECATED fallback: статический Bearer, если login не настроен
  EXPORTER_IMAGE_REPO=registry/.../langflow-agents   — префикс ожидаемого образа в ответе
  EXPORTER_MAX_PAYLOAD_BYTES=65536
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import json
import os
import re
import time
import uuid as uuidlib
from typing import AsyncIterator

import httpx
from fastapi import APIRouter, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from langflow.api.utils import CurrentActiveUser, DbSession
from langflow.services.database.models.flow.model import Flow

EXPORTER_ENABLED = os.environ.get("EXPORTER_ENABLED", "false").lower() in ("1", "true", "yes")
SFERA_URL = os.environ.get("SFERA__URL", "")
SFERA_TOKEN = os.environ.get("SFERA__TOKEN", "")
SFERA_LOGIN_URL = os.environ.get("SFERA__LOGIN_URL", "")
SFERA_USERNAME = os.environ.get("SFERA__USERNAME", "")
SFERA_PASSWORD = os.environ.get("SFERA__PASSWORD", "")
EXPORTER_IMAGE_REPO = os.environ.get("EXPORTER_IMAGE_REPO", "registry.local/langflow-agents").rstrip("/")
MAX_PAYLOAD = int(os.environ.get("EXPORTER_MAX_PAYLOAD_BYTES", "65536"))
SFERA_TIMEOUT = float(os.environ.get("EXPORTER_SFERA_TIMEOUT", "15"))
SFERA_TOKEN_DEFAULT_TTL = float(os.environ.get("EXPORTER_SFERA_TOKEN_TTL", "600"))
# внутренний CA Sfera: httpx по умолчанию берёт certifi и не видит системный bundle;
# приоритет: SSL_CERT_FILE (chart) -> системный bundle -> certifi
_SFERA_CA = os.environ.get("SSL_CERT_FILE") or (
    "/etc/ssl/certs/ca-certificates.crt"
    if os.path.exists("/etc/ssl/certs/ca-certificates.crt") else True)

AGENT_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])$")
TAG_RE = re.compile(r"^(?:v?\d+\.\d+(?:\.\d+)?(?:[-.][\w.]+)?|sha-[0-9a-f]{12})$")

# импорты, не считающиеся внешними зависимостями компонента
_IGNORED_IMPORTS = {
    "__future__", "typing", "os", "sys", "json", "re", "time", "math", "random",
    "hashlib", "base64", "uuid", "datetime", "collections", "dataclasses", "enum",
    "asyncio", "logging", "pathlib", "functools", "itertools", "abc", "copy",
    "lfx", "langflow", "custom_components",
}


def _snake(name: str) -> str:
    s = re.sub(r"(.)([A-Z][a-z]+)", r"\1_\2", name)
    s = re.sub(r"([a-z0-9])([A-Z])", r"\1_\2", s)
    return s.lower()


def _humanize(name: str) -> str:
    return re.sub(r"(?<!^)(?=[A-Z])", " ", name).strip()


def _slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (name or "").lower()).strip("-")
    return s[:63].rstrip("-")


def _node_code(template: dict) -> str:
    c = template.get("code")
    if isinstance(c, dict):
        v = c.get("value")
        return v if isinstance(v, str) else ""
    return c if isinstance(c, str) else ""


def extract_components(flow_data: dict) -> tuple[list[dict], list[str]]:
    """Кастомные компоненты flow: дедуп по (module, class_name); конфликты — в warnings."""
    found: dict[tuple[str, str], dict] = {}
    conflicts: set[str] = set()
    for n in flow_data.get("nodes") or []:
        d = n.get("data") or {}
        node = d.get("node") or {}
        code = _node_code(node.get("template") or {})
        if not code.strip():
            continue
        m = re.search(r"class\s+([A-Za-z_]\w*)", code)
        class_name = m.group(1) if m else (d.get("type") or "Component")
        module = "custom_components." + _snake(class_name)
        code_hash = hashlib.sha256(code.encode("utf-8")).hexdigest()[:12]
        imports = sorted(
            {mm.group(1).split(".")[0]
             for mm in re.finditer(r"^(?:from|import)\s+([A-Za-z_][\w.]*)", code, re.M)}
            - _IGNORED_IMPORTS
        )
        key = (module, class_name)
        prev = found.get(key)
        if prev and prev["code_hash"] != code_hash:
            conflicts.add(class_name)
            continue
        if not prev:
            found[key] = {
                "display_name": _humanize(class_name),
                "class_name": class_name,
                "module": module,
                "file_name": _snake(class_name) + ".py",
                "code_hash": code_hash,
                "dependencies": imports,
            }
    warnings = [f"в flow найдены разные версии компонента {c} — обновите узлы" for c in sorted(conflicts)]
    return list(found.values()), warnings


def _content_sha(flow_data: dict, components: list[dict]) -> str:
    blob = json.dumps({"flow": flow_data, "components": components}, sort_keys=True, ensure_ascii=False)
    return "sha-" + hashlib.sha256(blob.encode("utf-8")).hexdigest()[:12]


class ExporterComponent(BaseModel):
    display_name: str
    class_name: str
    module: str
    file_name: str
    code_hash: str
    dependencies: list[str] = Field(default_factory=list)


class ExporterPreviewResponse(BaseModel):
    flow_id: str
    flow_name: str
    flow_owner_id: str
    endpoint_name: str | None = None
    suggested_agent_name: str
    suggested_image_tag: str
    components: list[ExporterComponent]
    warnings: list[str] = Field(default_factory=list)


class ExportRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    agent_name: str | None = None
    image_tag: str | None = None
    dry_run: bool = False


class ExporterExportResponse(BaseModel):
    request_id: str
    flow_id: str
    flow_name: str
    agent_name: str
    image: str
    image_tag: str
    components_count: int
    sfera_project_id: str | None = None
    sfera_build_id: int | None = None
    sfera_queue_item_id: int | None = None
    sfera_build_number: str | None = None
    schedule_result: str
    status: str


def _err(code: int, msg: str, request_id: str | None = None):
    detail = {"error": msg}
    if request_id:
        detail["request_id"] = request_id
    raise HTTPException(code, detail)


def _require_enabled() -> None:
    if not EXPORTER_ENABLED:
        _err(503, "Экспортёр отключён (EXPORTER_ENABLED=false)")


async def _load_flow(flow_id: str, user, session) -> Flow:
    try:
        fid = uuidlib.UUID(flow_id)
    except (ValueError, TypeError):
        _err(400, "flow_id должен быть UUID")
    flow = (await session.execute(select(Flow).where(Flow.id == fid))).scalar_one_or_none()
    if flow is None:
        _err(404, "flow не найден")
    if not getattr(user, "is_superuser", False) and str(flow.user_id) != str(user.id):
        _err(403, "flow принадлежит другому пользователю")
    return flow


def _validate_flow(flow: Flow) -> dict:
    if getattr(flow, "is_component", False):
        _err(422, "flow_id указывает на компонент, а не на flow")
    data = flow.data if isinstance(flow.data, dict) else {}
    nodes, edges = data.get("nodes"), data.get("edges")
    if not isinstance(nodes, list) or not isinstance(edges, list) or not nodes:
        _err(422, "flow невалиден: data.nodes/data.edges пусты или отсутствуют")
    for n in nodes:
        if not isinstance(n, dict) or not isinstance(n.get("data"), dict):
            _err(422, "flow невалиден: узел без data")
    return data


def _endpoint_name(flow: Flow) -> str | None:
    return getattr(flow, "endpoint_name", None) or None


_SCHEDULE_MAP = {
    "Created": 202,
    "Existing": 409,
    "AlreadyBuilding": 409,
    "NoChangesDetected": 409,
    "Refused": 422,
    "NonBuildableJob": 422,
    "FreestyleResourceAccessDenied": 422,
    "TooLongQueue": 429,
    "TooLongPerProjectQueue": 429,
}


class _SferaAuth:
    """Кэш Bearer-токена Sfera: login ТУЗ, refresh по истечении/401, lock против шторм-логина."""

    def __init__(self) -> None:
        self._lock = asyncio.Lock()
        self._token = ""
        self._refresh = ""
        self._exp = 0.0

    @staticmethod
    def login_configured() -> bool:
        return bool(SFERA_LOGIN_URL and SFERA_USERNAME and SFERA_PASSWORD)

    def configured(self) -> bool:
        return self.login_configured() or bool(SFERA_TOKEN)

    def invalidate(self) -> None:
        self._token = ""
        self._exp = 0.0

    @staticmethod
    def _jwt_exp(token: str) -> float:
        try:
            payload = token.split(".")[1]
            payload += "=" * (-len(payload) % 4)
            exp = json.loads(base64.urlsafe_b64decode(payload)).get("exp")
            return float(exp) if exp else 0.0
        except Exception:
            return 0.0

    def _store(self, token: str, refresh: str) -> None:
        self._token = token
        self._exp = self._jwt_exp(token) or (time.time() + SFERA_TOKEN_DEFAULT_TTL)
        if refresh:
            self._refresh = refresh

    @staticmethod
    def _parse_tokens(r: httpx.Response) -> tuple[str, str]:
        try:
            d = r.json()
        except ValueError:
            _err(502, "Sfera login: некорректный ответ авторизации")
        if not isinstance(d, dict):
            _err(502, "Sfera login: некорректный ответ авторизации")
        src = d if "access_token" in d else (d.get("data") or d.get("result") or {})
        token = str(src.get("access_token") or "")
        refresh = str(src.get("refresh_token") or "")
        if not token:
            _err(502, "Sfera login: в ответе нет access_token")
        return token, refresh

    async def _try_refresh(self, client: httpx.AsyncClient) -> str:
        url = SFERA_LOGIN_URL.replace("/login", "/refresh")
        try:
            r = await client.post(url, json={"refresh_token": self._refresh})
        except (httpx.HTTPError, OSError):
            return ""
        if r.status_code != 200:
            return ""
        token, refresh = self._parse_tokens(r)
        self._store(token, refresh)
        return token

    async def _login(self, client: httpx.AsyncClient) -> str:
        try:
            r = await client.post(
                SFERA_LOGIN_URL,
                json={"username": SFERA_USERNAME, "password": SFERA_PASSWORD},
            )
        except (httpx.HTTPError, OSError):
            _err(502, "Sfera login: сервис авторизации недоступен")
        if r.status_code != 200:
            # тело ответа login не логируем: риск утечки токена/сообщений с кред-контекстом
            _err(502, f"Sfera login: авторизация не удалась (HTTP {r.status_code})")
        token, refresh = self._parse_tokens(r)
        self._store(token, refresh)
        return token

    async def get_token(self, client: httpx.AsyncClient) -> str:
        if not self.login_configured():
            return SFERA_TOKEN  # deprecated static fallback
        if self._token and time.time() < self._exp - 30:
            return self._token
        async with self._lock:
            if self._token and time.time() < self._exp - 30:
                return self._token
            if self._refresh:
                token = await self._try_refresh(client)
                if token:
                    return token
            return await self._login(client)


_auth = _SferaAuth()


async def _sfera_run(params: dict[str, str], request_id: str) -> dict:
    body = {
        "parameter": [{"name": k, "value": v} for k, v in params.items()],
        "cronAlways": False,
        "didCodeChange": False,
    }
    form = {"json": json.dumps(body, ensure_ascii=False)}
    try:
        async with httpx.AsyncClient(timeout=SFERA_TIMEOUT, verify=_SFERA_CA) as client:
            headers = {"Authorization": f"Bearer {await _auth.get_token(client)}"}
            r = await client.post(SFERA_URL, headers=headers, data=form)
            if r.status_code == 401:
                # токен протух/отозван: принудительный refresh/login и ровно один повтор
                _auth.invalidate()
                headers = {"Authorization": f"Bearer {await _auth.get_token(client)}"}
                r = await client.post(SFERA_URL, headers=headers, data=form)
                if r.status_code == 401:
                    _err(502, "Sfera: авторизация не принята (401)", request_id)
    except (httpx.HTTPError, OSError):
        # сетевая ошибка/таймаут: автоматический повтор запрещён (риск двойной сборки)
        _err(502, "Sfera недоступна", request_id)
    if r.status_code == 423:
        _err(423, "Sfera: прием в очередь запрещен", request_id)
    if r.status_code == 429:
        _err(429, "Sfera: очередь переполнена, повторите позже", request_id)
    if r.status_code >= 400:
        _err(502, f"Sfera вернула {r.status_code}: {r.text[:200]}", request_id)
    try:
        dto = r.json()
    except ValueError:
        _err(502, "Sfera вернула не-JSON", request_id)
    if not isinstance(dto, dict):
        _err(502, "Неожиданный ответ Sfera", request_id)
    return dto


def _sfera_project_id() -> str | None:
    m = re.search(r"/projects/([0-9a-fA-F-]{36})/run", SFERA_URL)
    return m.group(1).lower() if m else None


router = APIRouter()


@router.get("/flows/{flow_id}/preview", response_model=ExporterPreviewResponse,
            summary="Предпросмотр экспорта flow в lfx",
            description="Проверяет flow, собирает список кастомных компонентов, "
                        "предлагает agent_name/image_tag. Внешних вызовов не делает.")
async def preview_flow(
    flow_id: str,
    user: CurrentActiveUser,
    session: DbSession,
):
    _require_enabled()
    flow = await _load_flow(flow_id, user, session)
    data = _validate_flow(flow)
    components, warnings = extract_components(data)
    return ExporterPreviewResponse(
        flow_id=str(flow.id),
        flow_name=flow.name or "",
        flow_owner_id=str(flow.user_id),
        endpoint_name=_endpoint_name(flow),
        suggested_agent_name=_slug(flow.name or str(flow.id)),
        suggested_image_tag=_content_sha(data, components),
        components=components,
        warnings=warnings,
    )


@router.post("/flows/{flow_id}/export", response_model=ExporterExportResponse,
             status_code=202, summary="Запуск экспорта flow через Sfera",
             description="Повторно валидирует flow и запускает job exportFlow "
                         "через Sfera API runProject. dry_run — без вызова Sfera.")
async def export_flow(
    flow_id: str,
    req: ExportRequest,
    user: CurrentActiveUser,
    session: DbSession,
    idempotency_key: str | None = Header(None, alias="Idempotency-Key"),
):
    _require_enabled()
    flow = await _load_flow(flow_id, user, session)
    data = _validate_flow(flow)
    components, warnings = extract_components(data)
    if warnings:
        _err(422, "; ".join(warnings))
    agent_name = (req.agent_name or _slug(flow.name or str(flow.id))).lower()
    if not AGENT_RE.match(agent_name):
        _err(422, "agent_name: только [a-z0-9-], 1..63, без - по краям")
    image_tag = req.image_tag or _content_sha(data, components)
    if not TAG_RE.match(image_tag):
        _err(422, "image_tag: semver (v1.0.0) или sha-<12 hex>")

    request_id = idempotency_key or str(uuidlib.uuid4())
    components_json = json.dumps(components, ensure_ascii=False)
    params = {
        "flow_id": str(flow.id),
        "flow_owner_id": str(flow.user_id),
        "flow_name": flow.name or "",
        "agent_name": agent_name,
        "image_tag": image_tag,
        "request_id": request_id,
        "components_json": components_json,
    }
    payload_size = len(json.dumps(params, ensure_ascii=False).encode("utf-8"))
    if payload_size > MAX_PAYLOAD:
        params = {k: v for k, v in params.items() if k != "components_json"}
        params["components_count"] = str(len(components))
        payload_size = len(json.dumps(params, ensure_ascii=False).encode("utf-8"))
        if payload_size > MAX_PAYLOAD:
            _err(413, "components_json превышает лимит, compact mode тоже не проходит", request_id)

    result = {
        "request_id": request_id,
        "flow_id": str(flow.id),
        "flow_name": flow.name or "",
        "agent_name": agent_name,
        "image": f"{EXPORTER_IMAGE_REPO}/{agent_name}",
        "image_tag": image_tag,
        "components_count": len(components),
        "sfera_project_id": _sfera_project_id(),
        "sfera_build_id": None,
        "sfera_queue_item_id": None,
        "sfera_build_number": None,
        "schedule_result": "DryRun" if req.dry_run else "",
        "status": "dry_run" if req.dry_run else "queued",
    }
    if req.dry_run:
        return result
    if not SFERA_URL or not _auth.configured():
        _err(503, "Экспортёр не настроен: не заданы SFERA__URL и "
                  "(SFERA__LOGIN_URL/SFERA__USERNAME/SFERA__PASSWORD или SFERA__TOKEN)", request_id)

    dto = await _sfera_run(params, request_id)
    schedule = str(dto.get("scheduleResult") or "")
    code = _SCHEDULE_MAP.get(schedule, 502)
    if code != 202:
        _err(code, f"Sfera: scheduleResult={schedule}", request_id)
    result["sfera_build_id"] = dto.get("buildId")
    result["sfera_queue_item_id"] = dto.get("id")
    result["sfera_build_number"] = dto.get("buildNumber") or dto.get("number")
    result["schedule_result"] = schedule
    return JSONResponse(status_code=202, content=result)
