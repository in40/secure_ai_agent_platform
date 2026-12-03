#!/bin/bash
set -e
docker run --rm --entrypoint sh aso9864/langflow-v2:1.0.29-astra11 -c 'ls /app/custom_components/ | head; ls /app/custom_components/cib 2>&1'
set -a; source /home/sorokin/crawler/langflow-v2/secrets.env; set +a
docker rm -f a11dbg2 >/dev/null 2>&1 || true
docker run -d --name a11dbg2 -p 17896:7860 \
  -e LANGFLOW_SKIP_MCP_AUTO_INIT=true -e LANGFLOW_SUPERUSER=admin -e LANGFLOW_SUPERUSER_PASSWORD=testpass123 \
  -e LANGFLOW_AUTO_LOGIN=false -e VLLM_API_BASE="$VLLM_API_BASE" -e VLLM_API_KEY="$VLLM_API_KEY" -e VLLM_MODEL_NAME="$VLLM_MODEL_NAME" \
  aso9864/langflow-v2:1.0.29-astra11
for i in $(seq 1 80); do curl -sm2 http://127.0.0.1:17896/health >/dev/null 2>&1 && break; sleep 3; done
sleep 5
docker logs a11dbg2 2>&1 | grep -iE 'cib|bundle|extension load error' | head -10
T=$(curl -sm15 -X POST 'http://127.0.0.1:17896/api/v1/login' -d 'username=admin&password=testpass123' | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
curl -sm30 http://127.0.0.1:17896/api/v1/all -H "Authorization: Bearer $T" -o /tmp/all11c.json
python3 - <<'PY'
import json
d = json.load(open('/tmp/all11c.json'))
print('keys:', [k for k in d if 'cib' in k.lower() or 'custom' in k.lower()])
for k in d:
    if 'cib' in k.lower():
        v = d[k]
        print(k, '->', list(v)[:5] if isinstance(v, dict) else type(v))
PY
