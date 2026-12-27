p = "/app/.venv/lib/python3.13/site-packages/langflow/api/v1/files.py"
s = open(p).read()
old = '''    if not content_type.startswith("image"):
        raise HTTPException(status_code=500, detail=f"Content type {content_type} is not an image")'''
new = '''    # PATCHED-NONIMG: чат резолвит вложения через /files/images; отдаём и не-изображения
    # (nosniff + Content-Disposition: attachment ниже по-прежнему применяются).'''
if old in s:
    open(p, "w").write(s.replace(old, new))
    print("files.py patched")
elif "PATCHED-NONIMG" in s:
    print("files.py already patched")
else:
    raise SystemExit("PATTERN NOT FOUND — проверь files.py")
