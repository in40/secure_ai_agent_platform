"""STTWhisper — аудио → текст через faster-whisper (модель запечена в образ, in-process).

Не требует HTTP/STT_API_KEY: использует тот же синглтон модели, что и stt_router.
Файл берётся из FileInput (загрузка через playground/Files) или абсолютного пути.
"""
import os

from lfx.custom.custom_component.component import Component
from lfx.inputs.inputs import BoolInput, DropdownInput, FileInput, HandleInput, IntInput
from lfx.schema.message import Message
from lfx.template.field.base import Output


class STTWhisperComponent(Component):
    display_name = "Speech to Text (Whisper)"
    description = "faster-whisper small int8 (в процессе): аудиофайл → текст."
    icon = "audio-lines"
    name = "STTWhisper"

    inputs = [
        HandleInput(
            name="audio_input",
            display_name="Audio Path (from flow/API)",
            input_types=["Message", "Data", "Text", "File"],
            info="Путь к аудио из storage (например, '<uuid>/file.wav' из Files) — "
                 "задаётся связкой от ноды или переопределением inputs[] в POST /api/v1/run/{flow_id}. "
                 "Если задан — имеет приоритет над Audio File.",
            required=False,
            api_editable=True,
        ),
        FileInput(
            name="audio_path",
            display_name="Audio File",
            file_types=["wav", "mp3", "ogg", "flac", "m4a", "webm", "mp4"],
            required=True,
        ),
        DropdownInput(name="language", display_name="Language",
                      options=["ru", "en", "auto"], value="ru"),
        IntInput(name="beam_size", display_name="Beam Size", value=5, is_list=False),
        BoolInput(name="vad_filter", display_name="VAD Filter", value=False,
                  info="Пропуск тишины (чистее, чуть медленнее)."),
    ]

    outputs = [Output(display_name="Text", name="text", method="transcribe")]

    def _raw_value(self) -> str:
        src = getattr(self, "audio_input", None)
        if src is None or (isinstance(src, str) and not src.strip()):
            return str(self.audio_path or "").strip()
        # Message/Data/File/str -> строковый путь
        for attr in ("text", "path"):
            v = getattr(src, attr, None)
            if isinstance(v, str) and v.strip():
                return v.strip()
        data = getattr(src, "data", None)
        if isinstance(data, dict):
            for key in ("path", "file_path", "text"):
                v = data.get(key)
                if isinstance(v, str) and v.strip():
                    return v.strip()
        return str(src).strip()

    def _resolve(self) -> str:
        raw = self._raw_value()
        if not raw:
            msg = "Audio File не задан"
            raise ValueError(msg)
        if os.path.isabs(raw) and os.path.exists(raw):
            return raw
        for fn in (getattr(self, "get_full_path", None), getattr(self, "resolve_path", None)):
            if fn is None:
                continue
            try:
                p = fn(raw)
            except Exception:  # noqa: BLE001
                continue
            if p and os.path.exists(p):
                return str(p)
        for base in (os.environ.get("LANGFLOW_CONFIG_DIR", "/app/langflow"),
                     "/app/data/.langflow", "/app/data/storage"):
            p = os.path.join(base, "storage", raw.lstrip("/")) if base != "/app/data/storage" else os.path.join(base, raw.lstrip("/"))
            if os.path.exists(p):
                return p
        msg = f"Аудиофайл не найден: {raw}"
        raise FileNotFoundError(msg)

    def transcribe(self) -> Message:
        try:
                path = self._resolve()
                try:
                    import stt_router
                except ImportError as exc:
                    msg = "STT недоступен в этом образе (stt_router отсутствует)"
                    raise RuntimeError(msg) from exc
                model = stt_router._load_model()
                lang = None if str(self.language) == "auto" else str(self.language)
                segments, _info = model.transcribe(
                    path,
                    language=lang,
                    beam_size=int(self.beam_size or 5),
                    vad_filter=bool(self.vad_filter),
                )
                text = "".join(s.text for s in segments).strip()
                return Message(text=text)
        except Exception as exc:  # noqa: BLE001
            return Message(
                text=f"STT Whisper (ожидаемо): {exc}. Прикрепите аудиофайл (wav/mp3) к сообщению.",
                error=True,
            )
