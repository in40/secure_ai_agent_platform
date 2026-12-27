"""MeetingIngest: единый вход сценария «копилот совещаний» — текст или «АУДИО:<файл>».

Если в тексте есть «АУДИО:<имя>.wav» — ищем файл в хранилище flow (куда кладёт
POST /api/v1/files/upload/{flow_id}) и расшифровываем faster-whisper (синглтон stt_router).
Иначе текст проходит как есть — flow остаётся линейным, без условных веток.
"""
import os
import re

from lfx.custom.custom_component.component import Component
from lfx.inputs.inputs import MessageTextInput
from lfx.schema.message import Message
from lfx.template.field.base import Output

AUDIO_RE = re.compile(r"АУДИО[:：]\s*([\w.\-/]+\.(?:wav|mp3|ogg|m4a))", re.IGNORECASE)


class MeetingIngestComponent(Component):
    display_name = "Meeting Ingest (аудио/текст)"
    description = "Текст проходит как есть; «АУДИО:<файл>» → расшифровка faster-whisper из хранилища flow."
    icon = "mic"
    name = "MeetingIngest"

    inputs = [
        MessageTextInput(name="text", display_name="Текст или АУДИО:<файл>", required=True),
    ]

    outputs = [
        Output(name="message", display_name="Текст", method="build_message", types=["Message", "Str", "Text"]),
    ]

    def _resolve(self, name: str) -> str:
        if os.path.isabs(name) and os.path.exists(name):
            return name
        cfg = os.environ.get("LANGFLOW_CONFIG_DIR", "/app/langflow")
        flow_id = getattr(getattr(self, "graph", None), "flow_id", None)
        cands = []
        if flow_id:
            cands.append(os.path.join(cfg, f"flow-{flow_id}", name))
        cands += [os.path.join(cfg, name), os.path.join("/app/data/storage", name)]
        for p in cands:
            if os.path.exists(p):
                return p
        msg = f"аудиофайл не найден: {name}"
        raise FileNotFoundError(msg)

    def build_message(self) -> Message:
        raw = str(self.text or "")
        m = AUDIO_RE.search(raw)
        if not m:
            return Message(text=raw)
        name = m.group(1)
        try:
            import stt_router

            model = stt_router._load_model()
            path = self._resolve(name)
            segments, _info = model.transcribe(path, language="ru", beam_size=5)
            text = "".join(s.text for s in segments).strip()
            if not text:
                msg = "распознано пусто"
                raise ValueError(msg)
            return Message(text=f"[распознано из {name}] {text}")
        except Exception as exc:  # noqa: BLE001
            return Message(
                text=f"STT (ожидаемо): {exc}. Исходный текст без расшифровки:\n{raw}",
                error=True,
            )
