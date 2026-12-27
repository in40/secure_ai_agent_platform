"""keyword_router — ветвление по ключевым словам с реальным пропуском невыбранных веток.

Механизм тот же, что у штатного ConditionalRouter/SmartRouter (lfx 1.14):
stop(output) + graph.exclude_branches_conditionally — downstream невыбранной ветки не исполняется.
"""

from lfx.custom.custom_component.component import Component
from lfx.io import MessageTextInput, Output, StrInput
from lfx.schema.message import Message


class KeywordRouterComponent(Component):
    display_name = "Keyword Router"
    name = "KeywordRouter"
    icon = "git-branch"
    description = (
        "Пропускает сообщение только в одну ветку по ключевым словам (график / диаграмма / drawio / озвучка), "
        "иначе — в текстовую. Остальные ветки не исполняются."
    )

    inputs = [
        MessageTextInput(name="message", display_name="Сообщение", required=True),
        StrInput(name="kw_chart", display_name="Ключевые слова: график", value="график,чарт,chart,диаграмма gantt"),
        StrInput(name="kw_diagram", display_name="Ключевые слова: mermaid", value="мермейд,mermaid,схема,процесс"),
        StrInput(name="kw_drawio", display_name="Ключевые слова: draw.io", value="drawio,draw.io,draw"),
        StrInput(name="kw_tts", display_name="Ключевые слова: озвучка", value="озвуч,голос,аудио,tts,speech"),
    ]

    outputs = [
        Output(name="chart", display_name="→ График", method="route_chart", types=["Message"], group_outputs=True),
        Output(name="diagram", display_name="→ Mermaid", method="route_diagram", types=["Message"], group_outputs=True),
        Output(name="drawio", display_name="→ Draw.io", method="route_drawio", types=["Message"], group_outputs=True),
        Output(name="tts", display_name="→ Озвучка", method="route_tts", types=["Message"], group_outputs=True),
        Output(name="text", display_name="→ Текст", method="route_text", types=["Message"], group_outputs=True),
    ]

    _BRANCHES = ("chart", "diagram", "drawio", "tts", "text")

    def _as_message(self) -> Message:
        src = self.message
        if isinstance(src, Message):
            return src
        if isinstance(src, dict):
            return Message(text=str(src.get("text") or src))
        return Message(text=str(src or ""))

    def _chosen(self) -> str:
        text = self._as_message().text.lower()
        for branch, field in (("chart", "kw_chart"), ("diagram", "kw_diagram"),
                              ("drawio", "kw_drawio"), ("tts", "kw_tts")):
            words = [w.strip().lower() for w in str(getattr(self, field, "") or "").split(",") if w.strip()]
            if any(w in text for w in words):
                return branch
        return "text"

    def _route(self, branch: str):
        msg = self._as_message()
        if branch == self._chosen():
            return msg
        # ветка не выбрана: гасим её (transient + persistent, как у SmartRouter)
        self.stop(branch)
        excluded = getattr(self, "_excluded", None)
        if excluded is None:
            excluded = self._excluded = set()
        excluded.add(branch)
        vertex = getattr(self, "_vertex", None)
        if vertex is not None and getattr(vertex, "graph", None) is not None:
            vertex.graph.exclude_branches_conditionally(self._id, sorted(excluded))
        return None

    def route_chart(self):
        return self._route("chart")

    def route_diagram(self):
        return self._route("diagram")

    def route_drawio(self):
        return self._route("drawio")

    def route_tts(self):
        return self._route("tts")

    def route_text(self):
        return self._route("text")
