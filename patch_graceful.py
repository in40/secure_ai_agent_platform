import re

# 1) EPA: as_message ловит любые ошибки и возвращает Message с error=True
EPA_OLD = '''    async def as_message(self) -> Message:
        result = await self.build_response()
        return Message(text=json.dumps(result.data, ensure_ascii=False))'''
EPA_NEW = '''    async def as_message(self) -> Message:
        try:
            url = _as_text(self.url).strip()
            if not url.startswith(("http://", "https://")):
                msg = f"URL должен начинаться с http(s)://, получено: {url[:80]!r}"
                raise ValueError(msg)
            result = await self.build_response()
            return Message(text=json.dumps(result.data, ensure_ascii=False))
        except Exception as exc:  # noqa: BLE001
            return Message(
                text=f"EPA REST Call (демо-ошибка контракта): {type(exc).__name__}: {str(exc)[:200]}",
                error=True,
            )'''

# 2) FTL: text_response ловит ошибки парсинга
FTL_OLD = '''    if not messages:
        msg = "FrontendToolsLLM: в payload нет messages/q"
        raise ValueError(msg)
    return messages, tools'''

for p in ("/home/sorokin/crawler/langflow-v2-114/custom_components/epa_rest_component.py",
          "/home/sorokin/crawler/langflow-v2/custom_components/epa_rest_component.py"):
    s = open(p).read()
    if "демо-ошибки контракта" in s:
        print("epa already:", p)
        continue
    assert EPA_OLD in s, p
    s = s.replace(EPA_OLD, EPA_NEW)
    compile(s, p, "exec")
    open(p, "w").write(s)
    print("epa patched:", p)

for p in ("/home/sorokin/crawler/langflow-v2-114/custom_components/frontend_tools_component.py",
          "/home/sorokin/crawler/langflow-v2/custom_components/frontend_tools_component.py"):
    s = open(p).read()
    if "демо-ошибки контракта" in s:
        print("ftl already:", p)
        continue
    # обернём тело text_response: найдём метод и вставим try
    m = re.search(r"(    async def text_response\(self\) -> Message:\n)", s)
    assert m, p
    i = m.end()
    j = s.index("\n    async def ", i + 10) if "\n    async def " in s[i:] else len(s)
    body = s[i:j]
    indented = "".join(("        " + ln if ln.strip() else ln) + "\n" for ln in body.splitlines())
    new = (
        "        try:\n" + indented.rstrip("\n") + "\n"
        "        except Exception as exc:  # noqa: BLE001\n"
        "            return Message(\n"
        "                text=f\"Frontend Tools LLM (демо-ошибка контракта): {type(exc).__name__}: {str(exc)[:200]}\"\n"
        "                \"\\nДля этого компонента нужен клиент, объявляющий tools в запросе (mobile-контракт).\",\n"
        "                error=True,\n"
        "            )\n"
    )
    s = s[:i] + new + s[j:]
    compile(s, p, "exec")
    open(p, "w").write(s)
    print("ftl patched:", p)
