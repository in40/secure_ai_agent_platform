"""ChartRender: диаграммы-чарты из JSON-спеки через matplotlib — офлайн, без LLM/JS.

Спека (JSON):
{
  "type": "bar|hbar|line|area|pie|donut|scatter|hist|box|heatmap|radar|stacked_bar|gantt",
  "title": "...", "labels": [...], 
  "series": [{"name": "...", "data": [...], "left": [...](для gantt)}],
  "options": {"x_label","y_label","legend":true,"colors":[...],"dpi":120,"width":10,"height":6}
}
Кириллица — DejaVu (в образе). Выход — PNG в data-каталоге flow + Message.
"""

import json
import re
import uuid as uuidlib
from pathlib import Path

from lfx.custom import Component
from lfx.inputs.inputs import MessageTextInput
from lfx.schema.message import Message
from lfx.template.field.base import Output

_TYPES = ["bar", "hbar", "line", "area", "pie", "donut", "scatter", "hist", "box", "heatmap", "radar", "stacked_bar", "gantt"]


def _strip_fences(text: str) -> str:
    t = (text or "").strip()
    m = re.search(r"```(?:json)?\s*\n(.*?)```", t, re.DOTALL)
    return m.group(1).strip() if m else t


def render_chart(spec: dict, out_path: Path) -> Path:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    import numpy as np

    ctype = spec.get("type", "bar")
    if ctype not in _TYPES:
        msg = f"неизвестный тип чарта: {ctype} (допустимо: {', '.join(_TYPES)})"
        raise ValueError(msg)
    opts = spec.get("options") or {}
    labels = spec.get("labels") or []
    series = spec.get("series") or []
    if not series:
        msg = "spec.series пуст"
        raise ValueError(msg)
    fig, ax = plt.subplots(
        figsize=(float(opts.get("width", 10)), float(opts.get("height", 6))),
        dpi=int(opts.get("dpi", 120)),
        subplot_kw={"projection": "polar"} if ctype == "radar" else None,
    )
    colors = opts.get("colors") or None
    x = np.arange(max(len(labels), 1))

    if ctype in {"bar", "hbar", "stacked_bar"}:
        if ctype == "stacked_bar":
            bottom = np.zeros(len(labels))
            for s in series:
                vals = np.array(s["data"], dtype=float)
                ax.bar(labels, vals, bottom=bottom, label=s.get("name"))
                bottom += vals
        else:
            n = len(series)
            width = 0.8 / n
            for i, s in enumerate(series):
                pos = x + (i - (n - 1) / 2) * width
                (ax.barh if ctype == "hbar" else ax.bar)(pos, s["data"], width, label=s.get("name"), color=(colors[i % len(colors)] if colors else None))
                if ctype == "hbar":
                    ax.set_yticks(x, labels)
            if ctype != "hbar":
                ax.set_xticks(x, labels, rotation=30 if labels else 0, ha="right" if labels else "center")
    elif ctype in {"line", "area"}:
        for s in series:
            (ax.fill_between if ctype == "area" else ax.plot)(x, s["data"], label=s.get("name"))
        ax.set_xticks(x, labels)
    elif ctype in {"pie", "donut"}:
        vals = series[0]["data"]
        wedges, *_ = ax.pie(vals, labels=labels or [s.get("name", "") for s in series], autopct="%1.1f%%", colors=colors)
        if ctype == "donut":
            centre = plt.Circle((0, 0), 0.6, fc="white")
            ax.add_artist(centre)
    elif ctype == "scatter":
        for s in series:
            ax.scatter(s["data"], s.get("data2", s["data"]), label=s.get("name"))
    elif ctype == "hist":
        ax.hist([s["data"] for s in series], label=[s.get("name") for s in series])
    elif ctype == "box":
        data = [s["data"] for s in series]
        names = [s.get("name", "") for s in series]
        try:
            ax.boxplot(data, tick_labels=names)
        except TypeError:  # matplotlib < 3.9
            ax.boxplot(data, labels=names)
    elif ctype == "heatmap":
        im = ax.imshow(np.array(series[0]["data"], dtype=float), aspect="auto", cmap=opts.get("cmap", "viridis"))
        fig.colorbar(im, ax=ax)
        if labels:
            ax.set_xticks(range(len(labels)), labels, rotation=30, ha="right")
    elif ctype == "radar":
        angles = np.linspace(0, 2 * np.pi, len(labels), endpoint=False).tolist()
        angles_closed = angles + angles[:1]
        for s in series:
            vals = list(s["data"]) + s["data"][:1]
            ax.plot(angles_closed, vals, label=s.get("name"))
            ax.fill(angles_closed, vals, alpha=0.15)
        ax.set_thetagrids(np.degrees(angles), labels)
    elif ctype == "gantt":
        for i, s in enumerate(series):
            ax.barh(i, s["data"], left=s.get("left", [0] * len(s["data"])), label=s.get("name"))
        ax.set_yticks(range(len(series)), [s.get("name", "") for s in series])
        ax.invert_yaxis()

    if ctype not in {"pie", "donut", "radar"}:
        if opts.get("x_label"):
            ax.set_xlabel(opts["x_label"])
        if opts.get("y_label"):
            ax.set_ylabel(opts["y_label"])
        if opts.get("legend", len(series) > 1):
            ax.legend()
    if spec.get("title"):
        ax.set_title(spec["title"])
    fig.tight_layout()
    fig.savefig(out_path)
    plt.close(fig)
    return out_path


class ChartRender(Component):
    display_name = "Chart Render"
    description = "PNG-чарты из JSON-спеки (bar/line/pie/scatter/hist/box/heatmap/radar/gantt/...) офлайн."
    name = "ChartRender"

    inputs = [
        MessageTextInput(name="spec", display_name="Спека чарта (JSON)", required=True),
    ]

    outputs = [
        Output(name="message", display_name="Сообщение", method="build_message", types=["Message"]),
        Output(name="path", display_name="Путь к файлу", method="render_path", types=["str"]),
    ]

    def _out_dir(self) -> Path:
        import os

        root = Path(os.environ.get("LANGFLOW_CONFIG_DIR", "/app/langflow"))
        flow_id = getattr(getattr(self, "graph", None), "flow_id", None)
        out = root / "data" / (str(flow_id) if flow_id else "charts")
        out.mkdir(parents=True, exist_ok=True)
        return out

    def render_path(self) -> str:
        try:
            spec = json.loads(_strip_fences(self.spec))
            path = self._out_dir() / f"chart-{uuidlib.uuid4().hex[:12]}.png"
            render_chart(spec, path)
            return str(path)
        except Exception:  # noqa: BLE001
            return ""

    def build_message(self) -> Message:
        try:
            spec = json.loads(_strip_fences(self.spec))
        except json.JSONDecodeError as exc:
            return Message(text=f"Невалидный JSON спеки: {exc}. Верните исправленную спеку.", error=True)
        try:
            path = self._out_dir() / f"chart-{uuidlib.uuid4().hex[:12]}.png"
            render_chart(spec, path)
        except Exception as exc:  # noqa: BLE001
            return Message(text=f"Ошибка рендера чарта: {type(exc).__name__}: {str(exc)[:300]}", error=True)
        return Message(
            text=f"График: {path.name}",
            files=[str(path)],
            additional_properties={"chart_path": str(path), "type": spec.get("type")},
        )
