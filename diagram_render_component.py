"""DiagramRender: рендер диаграмм Mermaid в картинку без LLM/браузера (mmdr, Rust-движок).

Схема: LLM-нода готовит mermaid-код → этот компонент рендерит SVG/PNG офлайн.
PNG кладётся в data-каталог flow и отдаётся как Message(files=[...]) — чат langflow
показывает картинку. Ошибка рендера возвращается текстом (error=True), чтобы
ветка flows могла самокорректировать код.
"""

import re
import uuid as uuidlib
from pathlib import Path

from lfx.custom import Component
from lfx.inputs.inputs import DropdownInput, IntInput, MessageTextInput, StrInput
from lfx.schema.message import Message
from lfx.template.field.base import Output


def _strip_fences(text: str) -> str:
    t = (text or "").strip()
    m = re.search(r"```(?:mermaid|mindmap|json)?\s*\n(.*?)```", t, re.DOTALL)
    if m:
        return m.group(1).strip()
    return t


class DiagramRender(Component):
    display_name = "Diagram Render (Mermaid)"
    description = "Рендерит mermaid-описание в SVG/PNG без LLM и без браузера (mmdr). Модель готовит код — компонент рисует."
    documentation = "https://pypi.org/project/mmdr/"
    name = "DiagramRender"

    inputs = [
        MessageTextInput(
            name="diagram_code",
            display_name="Код диаграммы (mermaid)",
            info="Mermaid-код; ```-обёртки срезаются автоматически.",
            required=True,
        ),
        DropdownInput(
            name="format",
            display_name="Формат",
            options=["png", "svg"],
            value="png",
        ),
        DropdownInput(
            name="backend",
            display_name="Движок",
            options=["merman", "mermaid-rs-renderer"],
            value="merman",
            info="merman — паритет с официальным mermaid; mermaid-rs-renderer — быстрее.",
        ),
        IntInput(name="width", display_name="Ширина PNG, px", value=1200),
        StrInput(name="background", display_name="Фон", value="#ffffff"),
    ]

    outputs = [
        Output(name="message", display_name="Сообщение", method="build_message", types=["Message"]),
        Output(name="path", display_name="Путь к файлу", method="render_path", types=["str"]),
    ]

    def _render(self):
        import mmdr

        code = _strip_fences(self.diagram_code)
        if not code:
            msg = "Пустой код диаграммы"
            raise ValueError(msg)
        diagram = mmdr.render(code, backend=self.backend)
        return diagram

    def _out_dir(self) -> Path:
        root = Path(__import__("os").environ.get("LANGFLOW_CONFIG_DIR", "/app/langflow"))
        flow_id = getattr(getattr(self, "graph", None), "flow_id", None)
        out = root / "data" / (str(flow_id) if flow_id else "diagrams")
        out.mkdir(parents=True, exist_ok=True)
        return out

    def _file_name(self, ext: str) -> Path:
        return self._out_dir() / f"diagram-{uuidlib.uuid4().hex[:12]}.{ext}"

    def build_message(self) -> Message:
        try:
            diagram = self._render()
            if self.format == "svg":
                path = self._file_name("svg")
                path.write_text(diagram.svg(), encoding="utf-8")
            else:
                path = self._file_name("png")
                diagram.save(str(path), width=int(self.width or 1200), background=self.background or "#ffffff")
        except Exception as exc:  # noqa: BLE001
            return Message(
                text=f"Ошибка рендера диаграммы: {type(exc).__name__}: {str(exc)[:500]}\n"
                "Исправьте mermaid-код и повторите.",
                error=True,
            )
        return Message(
            text=f"Диаграмма: {path.name}",
            files=[str(path)],
            additional_properties={"diagram_path": str(path), "format": self.format},
        )

    def render_path(self) -> str:
        msg = self.build_message()
        return str(msg.additional_properties.get("diagram_path", ""))
