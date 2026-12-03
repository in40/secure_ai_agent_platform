#!/bin/bash
set -e
set -a; source /home/sorokin/crawler/langflow-v2/secrets.env; set +a
T=$(curl -sm15 -X POST 'http://127.0.0.1:7861/api/v1/login' -d "username=sorokin&password=${LANGFLOW_SUPERUSER_PASSWORD}" | python3 -c 'import sys,json;print(json.load(sys.stdin)["access_token"])')
K=$(curl -sm10 -X POST 'http://127.0.0.1:7861/api/v1/api_key/' -H "Authorization: Bearer $T" -H 'Content-Type: application/json' -d '{"name":"certfix-e2e"}' | python3 -c 'import sys,json;print(json.load(sys.stdin)["api_key"])')
curl -sm240 -X POST 'http://127.0.0.1:7861/api/v1/run/756454a0-d5c6-4473-a675-584c34e44d9f' \
  -H "x-api-key: $K" -H 'Content-Type: application/json' \
  -d '{"input_value":"Привет. Ответь одним предложением, что ты за модель.","stream":false}' \
  -o /tmp/certfix.json -w 'http=%{http_code} time=%{time_total}s\n'
sleep 3
docker exec langflow-v2-postgres psql -U langflow -tAc "select sender_name, left(text,200) from message where session_id='756454a0-d5c6-4473-a675-584c34e44d9f' order by \"timestamp\" desc limit 1;"
docker exec langflow-v2-postgres psql -U langflow -tAc "delete from apikey where name='certfix-e2e';" >/dev/null
