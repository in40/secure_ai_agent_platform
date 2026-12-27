#!/bin/bash
# Пересборка витринных flow + удаление всех старых ВИТРИНА-*
set -e
TOK=$(cat /tmp/lftok)
NEW=$(python3 /tmp/build_flows.py | tail -1)
echo "new: $NEW"
python3 - "$NEW" <<'PYEOF'
import json
import subprocess
import sys

new_ids = set(json.loads(sys.argv[1]).values())
tok = open("/tmp/lftok").read().strip()
out = subprocess.run(
    ["curl", "-s", "-H", f"Authorization: Bearer {tok}", "http://127.0.0.1:7861/api/v1/flows/"],
    capture_output=True, text=True,
).stdout
flows = json.loads(out)
if isinstance(flows, dict):
    flows = flows.get("flows", [])
for f in flows:
    if "ВИТРИНА" in f["name"] and f["id"] not in new_ids:
        r = subprocess.run(
            ["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "-X", "DELETE",
             "-H", f"Authorization: Bearer {tok}", f"http://127.0.0.1:7861/api/v1/flows/{f['id']}"],
            capture_output=True, text=True,
        )
        print("deleted", f["name"], r.stdout)
PYEOF
