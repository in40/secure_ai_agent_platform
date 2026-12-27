"""JsonExtract: достать из JSON-документа подобъект по точечному пути (chart, drawio, summary).

Нужен, чтобы один LLM-вызов возвращал весь JSON протокола, а каждый рендерер
получал только свою часть. Ошибки — человекочитаемое Message(error=True).
"""
import json
import re

from lfx.custom.custom_component.component import Component
from lfx.inputs.inputs import MessageTextInput, StrInput
from lfx.schema.message import Message
from lfx.template.field.base import Output

FENCE = re.compile(r"```(?:json)?\s*\n(.*?)```", re.DOTALL)


class JsonExtractComponent(Component):
    display_name = "JSON Extract (путь)"
    description = "Подобъект JSON по пути a.b.0; результат — JSON-строка или скаляр."
    icon = "braces"
    name = "JsonExtract"

    inputs = [
        MessageTextInput(name="payload", display_name="JSON", required=True),
        StrInput(name="path", display_name="Путь", info="Точечный путь, напр. chart или tasks.0.title. Пусто — весь объект."),
    ]

    outputs = [
        Output(name="message", display_name="Значение", method="build_message", types=["Data", "JSON", "Message", "Str", "Text"]),
    ]

    def build_message(self) -> Message:
        try:
            raw = str(self.payload or "")
            mm = FENCE.search(raw)
            if mm:
                raw = mm.group(1)
            data = json.loads(raw.strip())
            for part in str(self.path or "").strip(".").split("."):
                if not part:
                    continue
                if isinstance(data, dict):
                    data = data[part]
                elif isinstance(data, list):
                    data = data[int(part)]
                else:
                    raise KeyError(part)
            out = data if isinstance(data, str) else json.dumps(data, ensure_ascii=False)
            return Message(text=out)
        except Exception as exc:  # noqa: BLE001
            return Message(text=f"JSON Extract ({self.path}): {exc}", error=True)
