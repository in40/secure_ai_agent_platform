#!/usr/bin/env python3
"""Прогон всех витринных flow через run-API. Аргументы: name=id парами."""
import json
import subprocess
import sys

SK = open("/tmp/sk_key").read().strip()
INPUTS = {
    "text": "Продажи: Пн 12, Вт 19, Ср 8. Дай отчёт",
    "doc": "Обработай документ",
    "audio": "Привет, это тест аудио",
    "web": "найди новости про ИИ в РФ",
    "mobile": "тест мобильного контракта",
    "agent": "посчитай 2+2",
}

for pair in sys.argv[1:]:
    name, fid = pair.split("=", 1)
    body = json.dumps({"input_value": INPUTS[name], "session_id": f"qa-{name}", "stream": False}, ensure_ascii=False)
    p = subprocess.run(
        ["curl", "-s", "-X", "POST", "-H", f"x-api-key: {SK}", "-H", "Content-Type: application/json",
         "-d", body, "--max-time", "420", f"http://127.0.0.1:7861/api/v1/run/{fid}"],
        capture_output=True, text=True,
    )
    out = p.stdout
    try:
        d = json.loads(out)
    except Exception:
        print(f"[{name}] НЕ-JSON: {out[:200]}")
        continue
    if "detail" in d:
        det = d["detail"]
        try:
            det = json.loads(det).get("message", det)
        except Exception:
            pass
        print(f"[{name}] ОШИБКА: {str(det)[:220]}")
        continue
    texts, files = [], []
    for o in d.get("outputs", []):
        for oo in o.get("outputs", []):
            m = (oo.get("results") or {}).get("message") or {}
            data = m.get("data") or {}
            t = (data.get("text") or m.get("text") or "").strip()
            if t:
                texts.append(t[:120])
            for f in data.get("files") or m.get("files") or []:
                files.append(json.dumps(f, ensure_ascii=False)[:160])
    print(f"[{name}] OK, выводов: {len(texts)}")
    for t in texts:
        print("   text:", t.replace("\n", " ")[:120])
    for f in files:
        print("   file:", f)
