#!/bin/bash
# Верификация astra11: CIB-компоненты + observability-дефолт + E2E run
set -e
set -a; source /home/sorokin/crawler/langflow-v2/secrets.env; set +a
VBASE="$VLLM_API_BASE"; VKEY="$VLLM_API_KEY"; VMODEL="$VLLM_MODEL_NAME"
docker rm -f a11test >/dev/null 2>&1 || true
docker run -d --name a11test -p 17898:7860 \
  -e LANGFLOW_SKIP_MCP_AUTO_INIT=true -e LANGFLOW_SUPERUSER=admin -e LANGFLOW_SUPERUSER_PASSWORD=testpass123 \
  -e LANGFLOW_AUTO_LOGIN=false -e VLLM_API_BASE="$VBASE" -e VLLM_API_KEY="$VKEY" -e VLLM_MODEL_NAME="$VMODEL" -e VLLM_SSL_VERIFY=false \
  aso9864/langflow-v2:1.0.29-astra11
for i in $(seq 1 80); do curl -sm2 http://127.0.0.1:17898/health >/dev/null 2>&1 && break; sleep 3; done
echo "health: $(curl -sm5 http://127.0.0.1:17898/health)"
CT=$(curl -sm5 -o /dev/null -w '%{content_type}' http://127.0.0.1:17898/actuator/prometheus)
echo "actuator/prometheus ct=$CT (текст html = отключён, как и должно по умолчанию)"
docker logs a11test 2>&1 | grep -A2 'Инициализация observability' | head -3
T=$(curl -sm15 -X POST 'http://127.0.0.1:17898/api/v1/login' -d 'username=admin&password=testpass123' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -sm30 http://127.0.0.1:17898/api/v1/all -H "Authorization: Bearer $T" -o /tmp/all11.json
python3 - <<'PY'
import json
d = json.load(open('/tmp/all11.json'))
for name in ('CIBCustomvLLMModel', 'CIBNoThinkLLM'):
    found = [(cat, c.get('display_name')) for cat, v in d.items() if isinstance(v, dict)
             for k, c in v.items() if isinstance(c, dict) and c.get('name') == name]
    print(name, '->', found if found else 'NOT FOUND')
PY
# E2E: ChatInput -> CIBCustomvLLMModel -> ChatOutput
python3 - <<'PY'
import json
def h(o): return json.dumps(o, ensure_ascii=False).replace('"', 'œ')
d = json.load(open('/tmp/all11.json'))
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
            'data': {'id': nid, 'type': name, 'selected': False,
                     'node': c, 'template': c['template']}}
def edge(s, st, sn, sty, t, tf, tty, tt):
    sh = {'dataType': st, 'id': s, 'name': sn, 'output_types': sty}
    th = {'fieldName': tf, 'id': t, 'inputTypes': tty, 'type': tt}
    return {'id': f're-{s}-{t}-{tf}', 'source': s, 'target': t, 'sourceHandle': h(sh),
            'targetHandle': h(th), 'type': 'custom', 'animated': False,
            'data': {'sourceHandle': sh, 'targetHandle': th}}
nodes = [node('ChatInput', 'ChatInput-a11', 0, 0),
         node('CIBCustomvLLMModel', 'CIBCustomvLLMModel-a11', 400, 0),
         node('ChatOutput', 'ChatOutput-a11', 800, 0)]
edges = [edge('ChatInput-a11', 'ChatInput', 'message', ['Message'], 'CIBCustomvLLMModel-a11',
              'input_value', ['Message'], 'str'),
         edge('CIBCustomvLLMModel-a11', 'CIBCustomvLLMModel', 'text_output', ['Message'],
              'ChatOutput-a11', 'input_value',
              ['Data', 'JSON', 'DataFrame', 'Table', 'Message'], 'other')]
json.dump({'name': 'a11 cib e2e', 'is_component': False,
           'data': {'nodes': nodes, 'edges': edges, 'viewport': {'x': 0, 'y': 0, 'zoom': 0.7}}},
          open('/tmp/a11_flow.json', 'w'), ensure_ascii=False)
print('flow json ok')
PY
FID=$(curl -sm20 -X POST http://127.0.0.1:17898/api/v1/flows/ -H "Authorization: Bearer $T" -H 'Content-Type: application/json' --data-binary @/tmp/a11_flow.json | python3 -c 'import sys,json;print(json.load(sys.stdin)["id"])')
K=$(curl -sm10 -X POST 'http://127.0.0.1:17898/api/v1/api_key/' -H "Authorization: Bearer $T" -H 'Content-Type: application/json' -d '{"name":"a11e2e"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["api_key"])')
curl -sm240 -X POST "http://127.0.0.1:17898/api/v1/run/$FID" -H "x-api-key: $K" -H 'Content-Type: application/json' \
  -d '{"input_value":"Скажи одним словом: ты какая модель?","stream":false}' -o /tmp/a11run.json -w 'run http=%{http_code} time=%{time_total}s\n'
sleep 3
python3 - <<'PY'
import json
d = json.load(open('/tmp/a11run.json'))
outs = d.get('outputs') or d.get('display_outputs') or {}
print(json.dumps(outs, ensure_ascii=False)[:400])
PY
docker rm -f a11test >/dev/null && echo CLEANED
