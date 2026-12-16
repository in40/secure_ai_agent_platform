#!/bin/bash
# E2E: ChatInput -> STTWhisper(audio_input сокет) -> ChatOutput; путь = input_value
set -e
docker rm -f a12stt >/dev/null 2>&1 || true
docker run -d --name a12stt -p 17894:7860 \
  -e LANGFLOW_SKIP_MCP_AUTO_INIT=true -e LANGFLOW_SUPERUSER=admin -e LANGFLOW_SUPERUSER_PASSWORD=testpass123 \
  -e LANGFLOW_AUTO_LOGIN=false \
  -v /tmp/stt_comp/stt_whisper_component.py:/app/custom_components/stt_whisper_component.py:ro \
  aso9864/langflow-v2:1.0.29-astra13
for i in $(seq 1 100); do curl -sm2 http://127.0.0.1:17894/health >/dev/null 2>&1 && break; sleep 3; done
T=$(curl -sm15 -X POST 'http://127.0.0.1:17894/api/v1/login' -d 'username=admin&password=testpass123' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
UP=$(curl -sm30 -X POST "http://127.0.0.1:17894/api/v2/files" -H "Authorization: Bearer $T" -F "file=@/tmp/smoke.mp3" | python3 -c 'import sys,json;d=json.load(sys.stdin);print(d.get("path") or d.get("file_path"))')
echo "uploaded: $UP"
python3 - <<'PY'
import json
d = json.load(open('/tmp/all_stt.json'))
def comp(name):
    def walk(o):
        if isinstance(o, dict):
            if 'template' in o and (o.get('name') == name or o.get('_key') == name):
                return o
            for k, v in o.items():
                if isinstance(v, dict) and 'template' in v and k == name:
                    return v
                r = walk(v)
                if r: return r
        elif isinstance(o, list):
            for x in o:
                r = walk(x)
                if r: return r
    r = walk(d)
    if not r: raise SystemExit(f'no {name}')
    return r
def node(name, nid, x, y):
    c = comp(name)
    return {'id': nid, 'type': name, 'position': {'x': x, 'y': y},
            'data': {'id': nid, 'type': name, 'selected': False, 'node': c, 'template': c['template']}}
def h(o): return json.dumps(o, ensure_ascii=False).replace('"', 'œ')
ci = node('ChatInput', 'ChatInput-t1', -400, 0)
stt = node('STTWhisper', 'STTWhisper-t1', 0, 0)
co = node('ChatOutput', 'ChatOutput-t1', 500, 0)
e1sh = {'dataType': 'ChatInput', 'id': 'ChatInput-t1', 'name': 'message', 'output_types': ['Message']}
e1th = {'fieldName': 'audio_input', 'id': 'STTWhisper-t1', 'inputTypes': ['Message', 'Data', 'Text', 'File'], 'type': 'other'}
e2sh = {'dataType': 'STTWhisper', 'id': 'STTWhisper-t1', 'name': 'text', 'output_types': ['Message']}
e2th = {'fieldName': 'input_value', 'id': 'ChatOutput-t1', 'inputTypes': ['Message'], 'type': 'other'}
edges = [
    {'id': 'e-ci-stt', 'source': 'ChatInput-t1', 'target': 'STTWhisper-t1', 'sourceHandle': h(e1sh),
     'targetHandle': h(e1th), 'type': 'custom', 'data': {'sourceHandle': e1sh, 'targetHandle': e1th}},
    {'id': 'e-stt-co', 'source': 'STTWhisper-t1', 'target': 'ChatOutput-t1', 'sourceHandle': h(e2sh),
     'targetHandle': h(e2th), 'type': 'custom', 'data': {'sourceHandle': e2sh, 'targetHandle': e2th}},
]
json.dump({'name': 'stt-socket-flow', 'is_component': False,
           'data': {'nodes': [ci, stt, co], 'edges': edges, 'viewport': {'x': 0, 'y': 0, 'zoom': 0.7}}},
          open('/tmp/stt_sock_flow.json', 'w'), ensure_ascii=False)
print('flow json ok')
PY
FID=$(curl -sm20 -X POST http://127.0.0.1:17894/api/v1/flows/ -H "Authorization: Bearer $T" -H 'Content-Type: application/json' --data-binary @/tmp/stt_sock_flow.json | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
K=$(curl -sm10 -X POST 'http://127.0.0.1:17894/api/v1/api_key/' -H "Authorization: Bearer $T" -H 'Content-Type: application/json' -d '{"name":"sttsock"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["api_key"])')
curl -sm240 -X POST "http://127.0.0.1:17894/api/v1/run/$FID" -H "x-api-key: $K" -H 'Content-Type: application/json' \
  -d "{\"input_value\":\"$UP\",\"output_type\":\"text\",\"stream\":false}" -o /tmp/stt_run3.json -w 'run http=%{http_code} time=%{time_total}s\n'
python3 - <<'PY'
import json
s = json.dumps(json.load(open('/tmp/stt_run3.json')), ensure_ascii=False)
i = s.find('Сколько')
print('TEXT:', s[i:i+120] if i >= 0 else s[:300])
PY
docker rm -f a12stt >/dev/null && echo CLEANED
