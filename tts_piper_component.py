"""TtsPiper: офлайн-синтез речи (Piper, ONNX) — wav-файл в data-каталог flow.

Голоса лежат в TTS__VOICES_DIR (по умолчанию /app/tts-voices), скачиваются с
https://huggingface.co/rhasspy/piper-voices . В образ запечён ru_RU-dmitri-medium;
новые голоса добавляются файлами .onnx + .onnx.json без пересборки (volume).
"""

import os
import uuid as uuidlib
import wave
from pathlib import Path

from lfx.custom import Component
from lfx.inputs.inputs import MessageTextInput
from lfx.schema.message import Message
from lfx.template.field.base import Output

VOICES_DIR = Path(os.environ.get("TTS__VOICES_DIR", "/app/tts-voices"))


def list_voices() -> list[str]:
    return sorted(p.stem.replace(".onnx", "") for p in VOICES_DIR.glob("*.onnx")) if VOICES_DIR.is_dir() else []


class TtsPiper(Component):
    display_name = "TTS Piper (ru)"
    description = "Офлайн-синтез речи из текста (Piper ONNX) → wav. Без LLM и интернета."
    name = "TtsPiper"

    inputs = [
        MessageTextInput(name="text", display_name="Текст", required=True),
        MessageTextInput(
            name="voice",
            display_name="Голос",
            info="Имя файла голоса в TTS__VOICES_DIR без .onnx. Пусто — первый доступный.",
        ),
    ]

    outputs = [
        Output(name="message", display_name="Сообщение", method="build_message", types=["Message"]),
    ]

    def build_message(self) -> Message:
        try:
            from piper import PiperVoice
        except ImportError:
            return Message(text="Piper не установлен в образе", error=True)
        voices = list_voices()
        if not voices:
            return Message(text=f"Нет голосов в {VOICES_DIR}", error=True)
        name = (self.voice or "").strip() or voices[0]
        onnx = VOICES_DIR / f"{name}.onnx"
        if not onnx.is_file():
            return Message(text=f"Голос {name!r} не найден. Доступны: {', '.join(voices)}", error=True)
        try:
            voice = PiperVoice.load(str(onnx), config_path=str(onnx) + ".json")
            root = Path(os.environ.get("LANGFLOW_CONFIG_DIR", "/app/langflow"))
            flow_id = getattr(getattr(self, "graph", None), "flow_id", None)
            out = root / "data" / (str(flow_id) if flow_id else "tts")
            out.mkdir(parents=True, exist_ok=True)
            path = out / f"speech-{uuidlib.uuid4().hex[:12]}.wav"
            with wave.open(str(path), "wb") as w:
                voice.synthesize_wav(self.text, w)
        except Exception as exc:  # noqa: BLE001
            return Message(text=f"Ошибка синтеза: {type(exc).__name__}: {str(exc)[:300]}", error=True)
        return Message(
            text=f"Аудио: {path.name}",
            files=[str(path)],
            additional_properties={"audio_path": str(path), "voice": name},
        )
