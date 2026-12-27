"""JsonSchemaValidate: валидация JSON по JSON Schema (draft 2020-12) — без LLM.

Типовой ставится после LLM-ноды: модель выдала JSON → нода проверяет по схеме;
на ошибке возвращает error-Message со списком проблем — петля самокоррекции
отправляет текст обратно модели.
"""

import json
import re

from lfx.custom import Component
from lfx.inputs.inputs import MessageTextInput
from lfx.schema.message import Message
from lfx.template.field.base import Output


def _strip_fences(text: str) -> str:
    t = (text or "").strip()
    m = re.search(r"```(?:json)?\s*\n(.*?)```", t, re.DOTALL)
    return m.group(1).strip() if m else t


class JsonSchemaValidate(Component):
    display_name = "JSON Schema Validate"
    description = "Проверяет JSON по JSON Schema. Ошибка — error-выход для петли самокоррекции LLM."
    name = "JsonSchemaValidate"

    inputs = [
        MessageTextInput(name="payload", display_name="JSON (текст)", required=True),
        MessageTextInput(name="schema", display_name="JSON Schema", required=True),
    ]

    outputs = [
        Output(name="message", display_name="Сообщение", method="build_message", types=["Message"]),
        Output(name="data", display_name="Данные", method="parse_data", types=["dict", "list"]),
    ]

    def _validate(self):
        import jsonschema

        data = json.loads(_strip_fences(self.payload))
        schema = json.loads(_strip_fences(self.schema))
        validator = jsonschema.Draft202012Validator(schema)
        errors = sorted(validator.iter_errors(data), key=lambda e: list(e.path))
        return data, errors

    def build_message(self) -> Message:
        try:
            data, errors = self._validate()
        except json.JSONDecodeError as exc:
            return Message(text=f"Невалидный JSON: {exc}. Верните исправленный JSON без пояснений.", error=True)
        except Exception as exc:  # noqa: BLE001
            return Message(text=f"Невалидная схема: {exc}", error=True)
        if errors:
            lines = [f"- {'/'.join(str(p) for p in e.absolute_path) or '<root>'}: {e.message}" for e in errors[:10]]
            return Message(
                text="JSON не проходит схему. Исправьте и верните только JSON:\n" + "\n".join(lines),
                error=True,
            )
        return Message(text=json.dumps(data, ensure_ascii=False))

    def parse_data(self):
        try:
            data, errors = self._validate()
        except Exception:  # noqa: BLE001
            return {}
        return data if not errors else {}
