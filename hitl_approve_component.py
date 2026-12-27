"""HitlApprove: пауза flow до ручного согласования — без LLM.

Нода создаёт запрос (hitl_store), ждёт решения через страницу/API /approvals/
(см. hitl_router) с таймаутом. Результат: approved/denied/timeout error-Message —
дальше flow реагирует (например, шлёт уведомление или останавливается).
"""

import time

from lfx.custom import Component
from lfx.inputs.inputs import IntInput, MessageTextInput, StrInput
from lfx.schema.message import Message
from lfx.template.field.base import Output


class HitlApprove(Component):
    display_name = "HITL Approve"
    description = "Запрашивает ручное согласование (страница /approvals/ или API) и ждёт решения."
    name = "HitlApprove"

    inputs = [
        MessageTextInput(name="question", display_name="Что согласовываем", required=True),
        IntInput(name="timeout_seconds", display_name="Таймаут ожидания, с", value=600),
        IntInput(name="poll_seconds", display_name="Интервал опроса, с", value=3),
        StrInput(name="requested_by", display_name="Запросил (кто)"),
    ]

    outputs = [
        Output(name="message", display_name="Сообщение", method="build_message", types=["Message"]),
    ]

    def build_message(self) -> Message:
        try:
            import hitl_store
        except ImportError:
            return Message(text="hitl_store недоступен в образе", error=True)
        rec = hitl_store.create(self.question, self.requested_by or "")
        deadline = time.monotonic() + max(1, int(self.timeout_seconds or 600))
        while time.monotonic() < deadline:
            cur = hitl_store.get(rec["id"]) or rec
            if cur["status"] == "approved":
                return Message(
                    text=f"Согласовано ({cur['decided_by']})",
                    additional_properties={"approval_id": rec["id"], "decision": "approved"},
                )
            if cur["status"] == "denied":
                return Message(
                    text=f"Отклонено ({cur['decided_by']})",
                    error=True,
                    additional_properties={"approval_id": rec["id"], "decision": "denied"},
                )
            time.sleep(max(1, int(self.poll_seconds or 3)))
        return Message(
            text=f"Согласование не получено за {self.timeout_seconds} с (id {rec['id']})",
            error=True,
            additional_properties={"approval_id": rec["id"], "decision": "timeout"},
        )
