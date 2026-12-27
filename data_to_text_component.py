"""DataToText: конвертер Data/dict/Message → Message с читаемым текстом (JSON с отступами).

Нужен, чтобы выходы типа Data (verdict guard'а, отчёт PII) можно было показывать в ChatOutput.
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
            input_types=["Data", "JSON", "Dictionary", "Message", "Str", "Text", "dict"],
            required=True,
        ),
    ]

    outputs = [
        Output(name="message", display_name="Текст", method="build_message", types=["Message", "Str", "Text"]),
    ]

    def build_message(self) -> Message:
        v = self.value
        data = getattr(v, "data", v)
        if hasattr(data, "text") and isinstance(getattr(data, "text"), str):
            data = data.text
        if isinstance(data, (dict, list)):
            return Message(text=json.dumps(data, ensure_ascii=False, indent=1))
        return Message(text=str(data))
