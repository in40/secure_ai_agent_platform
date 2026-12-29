"""Юнит-тесты SferaAuth/exporter против mock-транспорта httpx (без сети).

Запуск: python3 test_exporter_auth.py
"""
import asyncio
import base64
import json
import os
import sys
import types

# заглушки langflow-импортов (модуль импортируется вне langflow-контура)
for name in ("langflow", "langflow.api", "langflow.api.utils",
             "langflow.services", "langflow.services.database",
             "langflow.services.database.models",
             "langflow.services.database.models.flow",
             "langflow.services.database.models.flow.model"):
    sys.modules.setdefault(name, types.ModuleType(name))
u = sys.modules["langflow.api.utils"]
u.CurrentActiveUser = None
u.DbSession = None
sys.modules["langflow.services.database.models.flow.model"].Flow = object

os.environ.update({
    "EXPORTER_ENABLED": "true",
    "SFERA__URL": "https://sfera.example/app/orchestration4/api/static/api/v1/projects/"
                  "e7e39cc6-f198-4302-be51-f1ba35255ead/run",
    "SFERA__LOGIN_URL": "https://api.sfera.example/api/auth/login",
    "SFERA__USERNAME": "tuzSfera",
    "SFERA__PASSWORD": "sup3r-s3cret",
    "SFERA__TOKEN": "",
})

import httpx  # noqa: E402
import exporter_router as er  # noqa: E402

CALLS = {"login": 0, "refresh": 0, "run": 0}
STATE = {"run_401_times": 0, "login_status": 200, "refresh_status": 200,
         "last_run_auth": "", "last_login_body": None}


def make_jwt(exp_offset: float) -> str:
    import time as _t
    payload = base64.urlsafe_b64encode(json.dumps({"exp": int(_t.time() + exp_offset)}).encode()).decode().rstrip("=")
    header = base64.urlsafe_b64encode(b"{}").decode().rstrip("=")
    return f"{header}.{payload}.sig"


def handler(request: httpx.Request) -> httpx.Response:
    path = request.url.path
    if path.endswith("/api/auth/login"):
        CALLS["login"] += 1
        STATE["last_login_body"] = json.loads(request.content)
        if STATE["login_status"] != 200:
            return httpx.Response(STATE["login_status"], json={"detail": "bad creds"})
        return httpx.Response(200, json={"access_token": make_jwt(3600),
                                         "refresh_token": "RT-1"})
    if path.endswith("/api/auth/refresh"):
        CALLS["refresh"] += 1
        if STATE["refresh_status"] != 200:
            return httpx.Response(STATE["refresh_status"], json={})
        return httpx.Response(200, json={"access_token": make_jwt(3600),
                                         "refresh_token": "RT-2"})
    if path.endswith("/run"):
        CALLS["run"] += 1
        STATE["last_run_auth"] = request.headers.get("authorization", "")
        if STATE["run_401_times"] > 0:
            STATE["run_401_times"] -= 1
            return httpx.Response(401, json={"detail": "token expired"})
        return httpx.Response(200, json={"scheduleResult": "Created", "buildId": 42, "id": 7})
    return httpx.Response(404)


_real_client = httpx.AsyncClient


def patched_client(**kw):
    kw["transport"] = httpx.MockTransport(handler)
    return _real_client(**kw)


httpx.AsyncClient = patched_client


def reset():
    for k in CALLS:
        CALLS[k] = 0
    STATE.update(run_401_times=0, login_status=200, refresh_status=200,
                 last_run_auth="", last_login_body=None)
    er._auth = er._SferaAuth()


def check(name, cond):
    print(("PASS" if cond else "FAIL"), name)
    if not cond:
        sys.exit(1)


async def main():
    # 1. успешный login + run с Bearer
    reset()
    dto = await er._sfera_run({"agent_name": "a"}, "req-1")
    check("login then run", CALLS == {"login": 1, "refresh": 0, "run": 1}
          and dto["scheduleResult"] == "Created")
    check("bearer sent", STATE["last_run_auth"].startswith("Bearer ") and
          len(STATE["last_run_auth"].split(".")) == 3)
    check("login json creds", STATE["last_login_body"] == {"username": "tuzSfera",
                                                           "password": "sup3r-s3cret"})

    # 2. повторный экспорт — токен из кэша, логина нет
    await er._sfera_run({"agent_name": "a"}, "req-2")
    check("cached token, no re-login", CALLS["login"] == 1 and CALLS["run"] == 2)

    # 3. параллельные экспорты — один login
    reset()
    await asyncio.gather(*[er._sfera_run({"agent_name": "a"}, f"p{i}") for i in range(5)])
    check("lock: single login", CALLS["login"] == 1 and CALLS["run"] == 5)

    # 4. 401 на run -> refresh -> один retry -> успех
    reset()
    await er._sfera_run({"agent_name": "a"}, "x")
    reset_keep = CALLS.copy()
    STATE["run_401_times"] = 1
    dto = await er._sfera_run({"agent_name": "a"}, "y")
    check("401 -> refresh -> retry ok", CALLS["refresh"] == 1 and dto["buildId"] == 42
          and CALLS["login"] == reset_keep["login"])

    # 5. 401 и после retry -> 502 без утечки
    reset()
    await er._sfera_run({"agent_name": "a"}, "x")  # прогретый токен
    STATE["run_401_times"] = 99
    STATE["refresh_status"] = 401
    STATE["login_status"] = 401
    try:
        await er._sfera_run({"agent_name": "a"}, "y")
        check("double 401 -> 502", False)
    except er.HTTPException as e:
        blob = json.dumps(e.detail, ensure_ascii=False)
        check("double 401 -> 502", e.status_code == 502 and "sup3r-s3cret" not in blob
              and "Bearer" not in blob)

    # 6. битые креды на login -> 502, пароль не светится
    reset()
    STATE["login_status"] = 401
    try:
        await er._sfera_run({"agent_name": "a"}, "z")
        check("bad creds -> 502", False)
    except er.HTTPException as e:
        check("bad creds -> 502", e.status_code == 502 and "sup3r-s3cret" not in str(e.detail))

    # 7. статический fallback: login-переменные пусты, SFERA__TOKEN задан
    reset()
    er.SFERA_LOGIN_URL, er.SFERA_USERNAME, er.SFERA_PASSWORD = "", "", ""
    er.SFERA_TOKEN = "STATIC-TOKEN"
    await er._sfera_run({"agent_name": "a"}, "s")
    check("static fallback", CALLS["login"] == 0 and STATE["last_run_auth"] == "Bearer STATIC-TOKEN")
    er.SFERA_LOGIN_URL = "https://api.sfera.example/api/auth/login"
    er.SFERA_USERNAME, er.SFERA_PASSWORD = "tuzSfera", "sup3r-s3cret"

    # 8. ни login, ни token -> configured() False (роут отдаст 503)
    er.SFERA_LOGIN_URL, er.SFERA_USERNAME, er.SFERA_PASSWORD, er.SFERA_TOKEN = "", "", "", ""
    check("unconfigured -> 503 flag", not er._auth.configured())
    er.SFERA_LOGIN_URL = "https://api.sfera.example/api/auth/login"
    er.SFERA_USERNAME, er.SFERA_PASSWORD, er.SFERA_TOKEN = "tuzSfera", "sup3r-s3cret", ""

    # 9. таймаут login -> 502
    reset()

    def timeout_handler(request):
        raise httpx.ConnectTimeout("boom", request=request)

    httpx.AsyncClient = lambda **kw: _real_client(transport=httpx.MockTransport(timeout_handler), **{k: v for k, v in kw.items() if k != "transport"})
    try:
        await er._sfera_run({"agent_name": "a"}, "t")
        check("login timeout -> 502", False)
    except er.HTTPException as e:
        check("login timeout -> 502", e.status_code == 502)
    finally:
        httpx.AsyncClient = patched_client

    print("ALL OK")


asyncio.run(main())
