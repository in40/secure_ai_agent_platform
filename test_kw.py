import json
import subprocess

SK = open("/tmp/sk_key").read().strip()
FID = "04ed0b86-9153-470b-b13b-b0ae2800d0ab"
CASES = [
    ("график", "Продажи: Пн 12, Вт 19. Нарисуй график"),
    ("mermaid", "Опиши процесс отчётности схемой mermaid"),
    ("drawio", "Сделай диаграмму в drawio по продажам"),
    ("озвучка", "Озвучь отчёт: Пн 12, Вт 19"),
    ("текст", "Дай отчёт по продажам: Пн 12, Вт 19"),
]
for label, text in CASES:
    body = json.dumps({"input_value": text, "session_id": f"kr-{label}", "stream": False}, ensure_ascii=False)
    p = subprocess.run(
        ["curl", "-s", "-X", "POST", "-H", f"x-api-key: {SK}", "-H", "Content-Type: application/json",
         "-d", body, "--max-time", "420", f"http://127.0.0.1:7861/api/v1/run/{FID}"],
        capture_output=True, text=True)
    try:
        d = json.loads(p.stdout)
    except Exception:
        print(f"[{label}] НЕ-JSON: {p.stdout[:150]}")
        continue
    if "detail" in d:
        print(f"[{label}] ОШИБКА: {str(d['detail'])[:180]}")
        continue
    texts = []
    for o in d.get("outputs", []):
        for oo in o.get("outputs", []):
            m = (oo.get("results") or {}).get("message") or {}
            data = m.get("data") or {}
            t = (data.get("text") or "").strip()
            if t:
                texts.append(t[:70])
    print(f"[{label}] выводов: {len(texts)} | " + " ; ".join(texts))
