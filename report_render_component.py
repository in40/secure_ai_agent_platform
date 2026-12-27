"""ReportRender: генерация отчётов DOCX/XLSX/PDF из данных — без LLM и внешних сервисов.

- docx: шаблон .docx с jinja-заполнителями (docxtpl) + JSON-данные → готовый файл;
- xlsx: JSON {"sheets":[{"name","rows":[[...]]}]} → workbook (openpyxl),
  первая строка листа оформляется как шапка;
- pdf: HTML-строка → PDF (WeasyPrint, кириллица через DejaVu).
LLM отдаёт только данные — вёрстка остаётся детерминированной.
"""

import json
import re
import uuid as uuidlib
from pathlib import Path

from lfx.custom import Component
from lfx.inputs.inputs import DropdownInput, MessageTextInput, StrInput
from lfx.schema.message import Message
from lfx.template.field.base import Output


def _strip_fences(text: str) -> str:
    t = (text or "").strip()
    m = re.search(r"```(?:json|html)?\s*\n(.*?)```", t, re.DOTALL)
    return m.group(1).strip() if m else t


def _out_dir(flow_id, sub: str) -> Path:
    import os

    root = Path(os.environ.get("LANGFLOW_CONFIG_DIR", "/app/langflow"))
    out = root / "data" / (str(flow_id) if flow_id else "reports") / sub
    out.mkdir(parents=True, exist_ok=True)
    return out


def make_docx(template_path: str, data: dict, out: Path) -> Path:
    from docxtpl import DocxTemplate

    tpl = DocxTemplate(template_path)
    tpl.render(data)
    tpl.save(str(out))
    return out


def make_xlsx(data: dict, out: Path) -> Path:
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    wb.remove(wb.active)
    sheets = data.get("sheets") or [{"name": "Sheet1", "rows": data.get("rows", [])}]
    for sh in sheets:
        ws = wb.create_sheet(title=str(sh.get("name", "Sheet"))[:31])
        for r_i, row in enumerate(sh.get("rows") or [], start=1):
            for c_i, val in enumerate(row, start=1):
                cell = ws.cell(row=r_i, column=c_i, value=val)
                if r_i == 1:
                    cell.font = Font(bold=True)
        for col_cells in ws.columns:
            width = max((len(str(c.value)) for c in col_cells if c.value is not None), default=8)
            ws.column_dimensions[col_cells[0].column_letter].width = min(width + 2, 60)
    wb.save(str(out))
    return out


def make_pdf(html: str, out: Path) -> Path:
    from weasyprint import HTML

    HTML(string=html).write_pdf(str(out))
    return out


class ReportRender(Component):
    display_name = "Report Render"
    description = "Отчёты DOCX (шаблон+данные), XLSX (таблицы) и PDF (HTML) — офлайн, без LLM."
    name = "ReportRender"

    inputs = [
        DropdownInput(name="format", display_name="Формат", options=["docx", "xlsx", "pdf"], value="docx"),
        MessageTextInput(
            name="data",
            display_name="Данные (JSON) или HTML для PDF",
            info="docx/xlsx — JSON; pdf — HTML-строка.",
            required=True,
        ),
        StrInput(
            name="template_path",
            display_name="Путь к .docx-шаблону",
            info="Файл на сервере (например, /app/langflow/data/<flow>/tpl.docx). Только для docx.",
        ),
    ]

    outputs = [
        Output(name="message", display_name="Сообщение", method="build_message", types=["Message"]),
        Output(name="path", display_name="Путь к файлу", method="render_path", types=["str"]),
    ]

    def _render(self) -> Path:
        fmt = self.format
        out = _out_dir(getattr(getattr(self, "graph", None), "flow_id", None), "")
        path = out / f"report-{uuidlib.uuid4().hex[:12]}.{fmt}"
        body = _strip_fences(self.data or "")
        if fmt == "pdf":
            return make_pdf(body, path)
        data = json.loads(body)
        if fmt == "docx":
            if not self.template_path or not Path(self.template_path).is_file():
                msg = f"шаблон не найден: {self.template_path!r}"
                raise ValueError(msg)
            return make_docx(self.template_path, data, path)
        return make_xlsx(data, path)

    def render_path(self) -> str:
        try:
            return str(self._render())
        except Exception:  # noqa: BLE001
            return ""

    def build_message(self) -> Message:
        try:
            path = self._render()
        except Exception as exc:  # noqa: BLE001
            return Message(text=f"Ошибка генерации отчёта: {type(exc).__name__}: {str(exc)[:300]}", error=True)
        return Message(
            text=f"Отчёт: {path.name}",
            files=[str(path)],
            additional_properties={"report_path": str(path), "format": self.format},
        )
