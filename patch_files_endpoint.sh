#!/bin/bash
# Разрешить /files/images отдавать не-изображения (wav/drawio/pdf) — чат строит на этот эндпоинт все вложения
set -e
F=/app/.venv/lib/python3.13/site-packages/langflow/api/v1/files.py
docker exec langflow-v2 sh -c "grep -q PATCHED-NONIMG $F && echo already || python3 - <<'PY'
p = '$F'
s = open(p).read()
old = '''    if not content_type.startswith(\"image\"):
        raise HTTPException(status_code=500, detail=f\"Content type {content_type} is not an image\")'''
new = '''    # PATCHED-NONIMG: чат резолвит вложения через /files/images; отдаём и не-изображения
    # (безопасность сохраняется nosniff + Content-Disposition: attachment ниже).'''
assert old in s
open(p, 'w').write(s.replace(old, new))
print('patched')
PY"
