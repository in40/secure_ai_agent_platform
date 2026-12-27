"""DrawioDiagram: генерация редактируемого файла draw.io (.drawio, mxGraph XML) без LLM.

Модель готовит описание — компонент рисует файл, открываемый в diagrams.net.
Два входных контракта (достаточно одного):
  1) diagram_json: {"nodes":[{"id","label","shape"}],"edges":[{"from","to","label"}]}
     shape: rect|rounded|diamond|ellipse|cylinder|parallelogram
  2) mermaid: подмножество mermaid-flowchart (A[подпись], B{решение}, C(фигура),
     -->, -->|подпись|, -.->, ==>; цепочки A --> B --> C).
Раскладка автоматическая: уровни от корней (BFS), направление TD или LR.
"""

import json
import re
import uuid as uuidlib
from pathlib import Path

from lfx.custom import Component
from lfx.inputs.inputs import DropdownInput, MessageTextInput
from lfx.schema.message import Message
from lfx.template.field.base import Output

_STYLES = {
    "rect": "rounded=0;whiteSpace=wrap;html=1;fillColor=#dae8fc;strokeColor=#6c8ebf;",
    "rounded": "rounded=1;whiteSpace=wrap;html=1;fillColor=#d5e8d4;strokeColor=#82b366;",
    "diamond": "rhombus;whiteSpace=wrap;html=1;fillColor=#ffe6cc;strokeColor=#d79b00;",
    "ellipse": "ellipse;whiteSpace=wrap;html=1;fillColor=#e1d5e7;strokeColor=#9673a6;",
    "cylinder": "shape=cylinder3;whiteSpace=wrap;html=1;bounded=1;size=12;fillColor=#f5f5f5;strokeColor=#666666;",
    "parallelogram": "shape=parallelogram;perimeter=parallelogramPerimeter;whiteSpace=wrap;html=1;",
}
_NODE_W, _NODE_H, _GAP_X, _GAP_Y = 180, 70, 260, 150


def _esc(text: str) -> str:
    return (
        str(text).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;")
    )


# ---------- mermaid flowchart subset ----------

_NODE_RE = re.compile(r"^([A-Za-z0-9_\u0400-\u04ff]+)\s*(?:\[(?=\[?)|[\{(])?(.*)$")
_EDGE_RE = re.compile(r"(==>|-->|-\.->|---)\s*(?:\|([^|]*)\|)?\s*$")


def parse_mermaid(src: str) -> dict:
    """Разбирает подмножество mermaid flowchart в {nodes, edges, direction}."""
    t = (src or "").strip()
    m = re.search(r"```(?:mermaid)?\s*\n(.*?)```", t, re.DOTALL)
    if m:
        t = m.group(1).strip()
    lines = [ln.strip() for ln in t.splitlines() if ln.strip()]
    if not lines or not re.match(r"^(flowchart|graph)\b", lines[0]):
        msg = "mermaid: первая строка должна быть 'flowchart TD|LR'"
        raise ValueError(msg)
    direction = "LR" if re.search(r"\b(LR|RL)\b", lines[0]) else "TD"
    nodes: dict[str, dict] = {}
    edges: list[dict] = []

    def node(nid: str, shape: str | None = None, label: str | None = None) -> str:
        n = nodes.setdefault(nid, {"id": nid, "shape": "rect", "label": nid})
        if label:
            n["label"] = label
        if shape:
            n["shape"] = shape
        return nid

    tok_re = re.compile(
        r"^([A-Za-z0-9_\u0400-\u04ff]+)"
        r"(?:\[([^\]]*)\]|\{([^}]*)\}|\(\(([^)]*)\)\)|\(\[([^ \]]*)\]\)|\(([^)]*)\))?$"
    )

    def parse_endpoint(tok: str) -> str:
        tok = tok.strip()
        m2 = tok_re.match(tok)
        if not m2:
            msg = f"mermaid: не разобрал узел: {tok!r}"
            raise ValueError(msg)
        nid, sq, curly, dbl, stadium, rnd = m2.groups()
        if sq is not None:
            return node(nid, "rect", sq)
        if curly is not None:
            return node(nid, "diamond", curly)
        if dbl is not None:
            return node(nid, "ellipse", dbl)
        if stadium is not None:
            return node(nid, "rounded", stadium)
        if rnd is not None:
            return node(nid, "rounded", rnd)
        return node(nid)

    for ln in lines[1:]:
        if re.match(r"^(subgraph|end|classDef|class |style |linkStyle|%%)", ln):
            continue
        parts = re.split(r"(==>|-->|-\.->|---)", ln)
        if len(parts) < 3:
            continue
        src_tok = parts[0]
        i = 1
        while i + 1 < len(parts) + 1 and i + 1 <= len(parts) - 1:
            arrow = parts[i]
            rest = parts[i + 1]
            lbl = ""
            m3 = re.match(r"^\|([^|]*)\|\s*(.*)$", rest)
            if m3:
                lbl, rest = m3.group(1).strip(), m3.group(2)
            a = parse_endpoint(src_tok)
            # rest может быть "B[label] C..." — берём первый токен до следующей стрелки (обработано split)
            b = parse_endpoint(rest)
            edges.append({"from": a, "to": b, "label": lbl, "dashed": arrow == "-.->"})
            src_tok = b
            i += 2
    return {"nodes": list(nodes.values()), "edges": edges, "direction": direction}


# ---------- layout + XML ----------


def _levels(nodes: list[dict], edges: list[dict]) -> dict[str, int]:
    incoming = {n["id"] for n in nodes}
    for e in edges:
        incoming.discard(e["to"])
    roots = [n["id"] for n in nodes if n["id"] in incoming] or [nodes[0]["id"]]
    level = dict.fromkeys(roots, 0)
    frontier = list(roots)
    while frontier:
        nxt = []
        for e in edges:
            if e["from"] in level and e["to"] not in level:
                level[e["to"]] = level[e["from"]] + 1
                nxt.append(e["to"])
            elif e["from"] in level and e["to"] in level and level[e["to"]] <= level[e["from"]]:
                level[e["to"]] = level[e["from"]] + 1
                nxt.append(e["to"])
        if not nxt:
            break
        frontier = nxt
    for n in nodes:
        level.setdefault(n["id"], 0)
    return level


def build_drawio_xml(graph: dict) -> str:
    nodes = graph.get("nodes") or []
    edges = graph.get("edges") or []
    if not nodes:
        msg = "граф пуст: нет узлов"
        raise ValueError(msg)
    direction = graph.get("direction", "TD")
    level = _levels(nodes, edges)
    by_level: dict[int, list[str]] = {}
    for n in nodes:
        by_level.setdefault(level[n["id"]], []).append(n["id"])
    pos: dict[str, tuple[int, int]] = {}
    for lv, ids in sorted(by_level.items()):
        for idx, nid in enumerate(ids):
            if direction == "LR":
                pos[nid] = (40 + lv * _GAP_X, 40 + idx * _GAP_Y)
            else:
                pos[nid] = (40 + idx * _GAP_X, 40 + lv * _GAP_Y)
    cells: list[str] = []
    for n in nodes:
        style = _STYLES.get(n.get("shape", "rect"), _STYLES["rect"])
        x, y = pos[n["id"]]
        cells.append(
            f'<mxCell id="{_esc(n["id"])}" value="{_esc(n.get("label", n["id"]))}" '
            f'style="{style}" vertex="1" parent="1">'
            f'<mxGeometry x="{x}" y="{y}" width="{_NODE_W}" height="{_NODE_H}" as="geometry"/></mxCell>'
        )
    for i, e in enumerate(edges):
        style = "edgeStyle=orthogonalEdgeStyle;html=1;rounded=1;"
        if e.get("dashed"):
            style += "dashed=1;"
        cells.append(
            f'<mxCell id="edge{i}" value="{_esc(e.get("label", ""))}" style="{style}" '
            f'edge="1" parent="1" source="{_esc(e["from"])}" target="{_esc(e["to"])}">'
            f'<mxGeometry relative="1" as="geometry"/></mxCell>'
        )
    return (
        '<mxfile host="langflow" agent="DiagramRender">'
        f'<diagram id="d-{uuidlib.uuid4().hex[:8]}" name="Page-1">'
        '<mxGraphModel dx="1200" dy="800" grid="1" gridSize="10" guides="1" tooltips="1" '
        'connect="1" arrows="1" fold="1" page="1" pageScale="1" pageWidth="1200" pageHeight="800">'
        '<root><mxCell id="0"/><mxCell id="1" parent="0"/>' + "".join(cells) +
        "</root></mxGraphModel></diagram></mxfile>"
    )


class DrawioDiagram(Component):
    display_name = "Diagram Draw.io"
    description = "Генерирует редактируемый .drawio из JSON-графа или mermaid-flowchart. Без LLM и внешних сервисов."
    name = "DrawioDiagram"

    inputs = [
        MessageTextInput(
            name="diagram_json",
            display_name="Граф (JSON)",
            info='{"nodes":[{"id","label","shape"}],"edges":[{"from","to","label"}]}; shape: rect|rounded|diamond|ellipse|cylinder|parallelogram',
        ),
        MessageTextInput(
            name="mermaid",
            display_name="Или mermaid-flowchart",
            info="Подмножество: A[подпись], B{решение}, C(скругл.), -->, -->|подпись|, -.->, ==>",
        ),
        DropdownInput(
            name="direction",
            display_name="Направление",
            options=["TD", "LR"],
            value="TD",
            info="Используется для JSON-входа; для mermaid берётся из его первой строки.",
        ),
    ]

    outputs = [
        Output(name="message", display_name="Сообщение", method="build_message", types=["Message"]),
        Output(name="xml", display_name="mxGraph XML", method="render_xml", types=["str"]),
    ]

    def _graph(self) -> dict:
        raw = (self.diagram_json or "").strip()
        if raw:
            m = re.search(r"```(?:json)?\s*\n(.*?)```", raw, re.DOTALL)
            if m:
                raw = m.group(1).strip()
            data = json.loads(raw)
            data.setdefault("direction", self.direction or "TD")
            return data
        if (self.mermaid or "").strip():
            return parse_mermaid(self.mermaid)
        msg = "Заполните diagram_json или mermaid"
        raise ValueError(msg)

    def _out_dir(self) -> Path:
        import os

        root = Path(os.environ.get("LANGFLOW_CONFIG_DIR", "/app/langflow"))
        flow_id = getattr(getattr(self, "graph", None), "flow_id", None)
        out = root / "data" / (str(flow_id) if flow_id else "diagrams")
        out.mkdir(parents=True, exist_ok=True)
        return out

    def render_xml(self) -> str:
        return build_drawio_xml(self._graph())

    def build_message(self) -> Message:
        try:
            xml = self.render_xml()
        except Exception as exc:  # noqa: BLE001
            return Message(
                text=f"Ошибка построения .drawio: {type(exc).__name__}: {str(exc)[:500]}\nИсправьте описание.",
                error=True,
            )
        path = self._out_dir() / f"diagram-{uuidlib.uuid4().hex[:12]}.drawio"
        path.write_text(xml, encoding="utf-8")
        return Message(
            text=f"Файл draw.io: {path.name}",
            files=[str(path)],
            additional_properties={"diagram_path": str(path), "nodes": len(self._graph()["nodes"])},
        )
