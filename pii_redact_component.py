"""PiiRedact: редакция персональных данных (РФ) в тексте — без LLM и внешних библиотек.

Детерминированные regex-ентитости: ИНН, ОГРН, СНИЛС, банковские карты (LUHN),
телефон, email, паспорт РФ (серия+номер, только с контекстным словом).
Режимы: mask (***), placeholder (<ИНН>), remove.
Амбивалентные чистые числа (ИНН-10/ОГРН/паспорт) требуют контекстного слова рядом,
чтобы не выжигать даты и суммы.
"""

import re

from lfx.custom import Component
from lfx.inputs.inputs import DropdownInput, MessageTextInput
from lfx.schema.message import Message
from lfx.template.field.base import Output


def _luhn(num: str) -> bool:
    digits = [int(d) for d in num if d.isdigit()]
    if not 13 <= len(digits) <= 19:
        return False
    total = 0
    for i, d in enumerate(reversed(digits)):
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _mask_keep_format(text: str, repl: str = "*") -> str:
    return "".join(repl if ch.isdigit() else ch for ch in text)


def _ctx_near(text: str, kw_pattern: str, span: tuple[int, int], window: int = 60) -> bool:
    lo, hi = max(0, span[0] - window), min(len(text), span[1] + window)
    return re.search(kw_pattern, text[lo:hi], re.IGNORECASE) is not None


def redact(text: str, mode: str = "mask") -> tuple[str, dict[str, int]]:
    found: dict[str, int] = {}
    kw_inn = r"инн|свидетельств|организаци"
    kw_snils = r"снилс|страхов"
    kw_ogrn = r"огрн"
    kw_passport = r"паспорт"

    def emit(name: str):
        found[name] = found.get(name, 0) + 1

    def sub(pattern: str, name: str, *, ctx: str | None = None, luhn: bool = False, mask_full: bool = False):
        nonlocal text

        def repl(m: re.Match) -> str:
            if ctx and not _ctx_near(text, ctx, m.span()):
                return m.group(0)
            if luhn and not _luhn(m.group(0)):
                return m.group(0)
            emit(name)
            if mode == "placeholder":
                return f"<{name}>"
            if mode == "remove":
                return ""
            if mask_full:
                return "***"
            return _mask_keep_format(m.group(0))

        text = re.sub(pattern, repl, text, flags=re.IGNORECASE)

    sub(r"\b\d{4}[-\s]?\d{6}[-\s]?\d{6}\b|\b\d{3}-\d{3}-\d{3}\s?\d{2}\b", "СНИЛС", ctx=kw_snils)
    sub(r"\b\d{2}[-\s]?\d{6}\b(?!\s?(?:г\.|года|год))", "ПАСПОРТ", ctx=kw_passport)
    sub(r"\b\d{12}\b", "ИНН")
    sub(r"\b\d{10}\b", "ИНН10", ctx=kw_inn)
    sub(r"\b\d{15}\b", "ОГРН", ctx=kw_ogrn)
    sub(r"(?:\+7|8)[\s(-]?\d{3,4}[\s)-]?[\s-]?\d{3}[\s-]?\d{2}[\s-]?\d{2}?", "ТЕЛЕФОН")
    sub(r"\b(?:\d[ -]?){15,16}\b", "КАРТА", luhn=True)
    sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "EMAIL", mask_full=True)
    return text, found


class PiiRedact(Component):
    display_name = "PII Redact (РФ)"
    description = "Редакция ПДн: ИНН/ОГРН/СНИЛС/карты(LUHN)/телефон/email/паспорт. Детерминированно, без LLM."
    name = "PiiRedact"

    inputs = [
        MessageTextInput(name="text", display_name="Текст", required=True),
        DropdownInput(
            name="mode",
            display_name="Режим",
            options=["mask", "placeholder", "remove"],
            value="mask",
        ),
    ]

    outputs = [
        Output(name="message", display_name="Сообщение", method="build_message", types=["Data", "JSON", "Message", "Str", "Text"], group_outputs=True),
        Output(name="report", display_name="Отчёт о находках", method="findings", types=["Data", "JSON", "Message", "Str", "Text"], group_outputs=True),
    ]

    def build_message(self) -> Message:
        try:
            redacted, found = redact(self.text or "", self.mode)
        except Exception as exc:  # noqa: BLE001
            return Message(text=f"Ошибка обработки: {exc}", error=True)
        msg = Message(text=redacted)
        msg.additional_properties = {"pii_found": found}
        return msg

    def findings(self) -> dict:
        try:
            _, found = redact(self.text or "", self.mode)
        except Exception:  # noqa: BLE001
            return {}
        return found
