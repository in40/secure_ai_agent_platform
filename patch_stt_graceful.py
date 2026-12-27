import re

OLD = "    def transcribe(self) -> Message:\n"
NEW_TAIL = (
    "        except Exception as exc:  # noqa: BLE001\n"
    "            return Message(\n"
    "                text=f\"STT Whisper (ожидаемо): {exc}. Прикрепите аудиофайл (wav/mp3) к сообщению.\",\n"
    "                error=True,\n"
    "            )\n"
)

for p in ("/home/sorokin/crawler/langflow-v2-114/custom_components/stt_whisper_component.py",
          "/home/sorokin/crawler/langflow-v2/custom_components/stt_whisper_component.py"):
    s = open(p).read()
    if "ожидаемо" in s:
        print("already:", p)
        continue
    i = s.index(OLD) + len(OLD)
    nxt = s.find("\n    def ", i)
    if nxt < 0:
        nxt = len(s)
    body = s[i:nxt]
    indented = "".join(("        " + ln if ln.strip() else ln) + "\n" for ln in body.splitlines())
    s = s[:i] + "        try:\n" + indented.rstrip("\n") + "\n" + NEW_TAIL + s[nxt:]
    compile(s, p, "exec")
    open(p, "w").write(s)
    print("stt patched:", p)
