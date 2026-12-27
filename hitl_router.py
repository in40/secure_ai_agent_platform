"""HITL-роутер: страница и API согласований, монтируется в langflow (/approvals/*).

Авторизация — заголовок/параметр key = HITL__KEY (env). Страница /approvals/ —
список ожидающих с кнопками «Одобрить/Отклонить».
"""

import os

from fastapi import FastAPI, Header, HTTPException, Query
from fastapi.responses import HTMLResponse

import hitl_store

PAGE = """<!doctype html><html lang=ru><head><meta charset=utf-8><title>Согласования</title>
<style>body{font-family:system-ui;max-width:860px;margin:2rem auto}table{border-collapse:collapse;width:100%}
td,th{border:1px solid #ccc;padding:6px;text-align:left}button{margin:2px;padding:4px 10px}</style></head><body>
<h2>Запросы на согласование</h2><p>Ключ API: <input id=k placeholder="HITL__KEY"></p><div id=list></div>
<script>
async function load(){const k=document.getElementById('k').value;
const r=await fetch('/approvals/api/list?key='+encodeURIComponent(k));if(!r.ok){list.innerText='Ошибка '+r.status;return}
const d=await r.json();list.innerHTML='<table><tr><th>ID</th><th>Запрос</th><th>Статус</th><th></th></tr>'+
 d.map(x=>`<tr><td>${x.id}</td><td>${x.message}</td><td>${x.status}</td><td>${x.status==='pending'?
 `<button onclick="dec('${x.id}','approved')">Одобрить</button><button onclick="dec('${x.id}','denied')">Отклонить</button>`:''}</td></tr>`).join('')+'</table>'}
async function dec(id,s){const k=document.getElementById('k').value;
await fetch(`/approvals/api/${id}/decision?key=`+encodeURIComponent(k),{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({decision:s,by:'web'})});load()}
document.getElementById('k').addEventListener('change',load);load();
</script></body></html>"""


def _check(key: str | None, key_hdr: str | None) -> None:
    need = os.environ.get("HITL__KEY", "")
    if not need:
        raise HTTPException(503, "HITL__KEY не задан — согласования отключены")
    if (key or key_hdr) != need:
        raise HTTPException(401, "неверный ключ")


def register(app) -> None:
    api = FastAPI(title="HITL approvals")

    @api.get("/", response_class=HTMLResponse, include_in_schema=False)
    def page():
        return PAGE

    @api.get("/api/list")
    def lst(status: str | None = Query(None), key: str | None = Query(None), x_key: str | None = Header(None)):
        _check(key, x_key)
        return hitl_store.list_all(status)

    @api.get("/api/{rid}")
    def get_one(rid: str, key: str | None = Query(None), x_key: str | None = Header(None)):
        _check(key, x_key)
        rec = hitl_store.get(rid)
        if rec is None:
            raise HTTPException(404)
        return rec

    @api.post("/api/{rid}/decision")
    def decide(rid: str, body: dict, key: str | None = Query(None), x_key: str | None = Header(None)):
        _check(key, x_key)
        if body.get("decision") not in ("approved", "denied"):
            raise HTTPException(422, "decision: approved|denied")
        rec = hitl_store.decide(rid, body["decision"], str(body.get("by", "")))
        if rec is None:
            raise HTTPException(404)
        return rec

    app.mount("/approvals", api)
