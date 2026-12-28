"""DataToText: конвертер Data/dict/Message → Message с читаемым текстом (pretty JSON).

Нужен, чтобы выходы типа Data (verdict guard'а, отчёт PII) можно было показывать в ChatOutput.
У Data отбрасываем поле text (дублирует основной поток), показываем вердикты/счётчики.
"""
import json

from lfx.custom.custom_component.component import Component
from lfx.inputs.inputs import HandleInput
from lfx.schema.message import Message
from lfx.template.field.base import Output


class DataToTextComponent(Component):
    display_name = "Data → Text"
    description = "Data/dict/JSON/Message → текстовое Message (pretty JSON)."
    icon = "text-cursor-input"
    name = "DataToText"

    inputs = [
        HandleInput(
            name="value",
            display_name="Значение",
            input_types=["Data", "JSON", "Dictionary", "Message", "Str", "Text"],
            required=True,
        ),
    ]

    outputs = [
        Output(name="message", display_name="Текст", method="build_message", types=["Message", "Str", "Text"]),
    ]

    def build_message(self) -> Message:
        v = self.value
        try:
            if hasattr(v, "model_dump"):
                d = {k: x for k, x in v.model_dump().items() if k not in ("text", "data", "default_value", "text_key")}
                ap = getattr(v, "additional_properties", None)
                if isinstance(ap, dict):
                    d.update({k: x for k, x in ap.items() if k != "text"})
                if d:
                    return Message(text=json.dumps(d, ensure_ascii=False, indent=1))
            if hasattr(v, "data") and isinstance(v.data, dict):
                dd = {k: x for k, x in v.data.items() if k != "text"}
                return Message(text=json.dumps(dd or v.data, ensure_ascii=False, indent=1))
            if isinstance(v, (dict, list)):
                return Message(text=json.dumps(v, ensure_ascii=False, indent=1))
            if hasattr(v, "text") and isinstance(v.text, str):
                return Message(text=v.text)
            return Message(text=str(v))
        except Exception as exc:  # noqa: BLE001
            return Message(text=f"Data → Text: {exc}", error=True)
