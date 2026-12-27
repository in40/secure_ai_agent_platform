import json
import re
import subprocess
import threading
import time

FLOW = "ba85c9b1-4958-491f-b921-2ee3ce0630d3"
KEY = open("/tmp/sk_key").read().strip()
HITL = [l.split("=", 1)[1].strip() for l in open("/home/sorokin/crawler/langflow-v2/secrets.env") if l.startswith("HITL__KEY")][0]

SAMPLE = open("/tmp/sample_notes.txt").read()


def curl(args):
    return subprocess.run(["curl", "-s", "--max-time", "400"] + args, capture_output=True, text=True).stdout


result = {}


def do_run():
    body = json.dumps({"input_value": SAMPLE, "session_id": "test-a-1", "stream": False})
    out = curl(["-X", "POST", "-H", f"x-api-key: {KEY}", "-H", "Content-Type: application/json",
                "-d", body, f"http://127.0.0.1:7861/api/v1/run/{FLOW}"])
    result["resp"] = out


t = threading.Thread(target=do_run)
t.start()
approved = False
while t.is_alive():
    time.sleep(4)
    if approved:
        continue
    lst = curl(["-H", f"x-key: {HITL}", f"http://127.0.0.1:7861/approvals/api/list?key={HITL}"])
    try:
        items = json.loads(lst)
    except Exception:
        continue
    for it in items:
        if it.get("status") == "pending":
            print("PENDING:", it["id"], it["question"][:80])
            curl(["-X", "POST", "-H", f"x-key: {HITL}", "-H", "Content-Type: application/json",
                  "-d", json.dumps({"decision": "approved", "by": "test"}),
                  f"http://127.0.0.1:7861/approvals/api/{it['id']}/decision?key={HITL}"])
            approved = True
t.join()

resp = result.get("resp", "")
print("=== run response", len(resp), "bytes")
try:
    j = json.loads(resp)
    outs = j.get("outputs", [])
    print("output entries:", len(outs))
    def walk(o):
        if isinstance(o, dict):
            if "message" in o and isinstance(o["message"], dict) and (o["message"].get("data")):
                yield o["message"]
            for v in o.values():
                yield from walk(v)
        elif isinstance(o, list):
            for v in o:
                yield from walk(v)
    for m in walk(j):
        d = m.get("data") or {}
        text = (d.get("text") or "")[:160].replace("\n", " ⏎ ")
        files = d.get("files")
        print("-", ("ERR " if m.get("error") else "ok "), text[:150], "| files:", files)
except Exception as e:
    print("parse fail:", e, resp[:500])
