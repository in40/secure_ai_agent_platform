#!/usr/bin/env python3
"""Витринный flow «ВСЕ-КОМПОНЕНТЫ» для langflow2 (astra25): 30 кастомных компонентов, 6 веток."""
import copy
import json
import random
import re
import string
import urllib.request

BASE = "http://127.0.0.1:7861/api/v1"
TOKEN = open("/tmp/lftok").read().strip()


def api(path, data=None):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
        method="POST" if data else "GET",
    )
    return json.loads(urllib.request.urlopen(req).read())


WIDE = ["Data", "Message", "Str", "Text", "JSON", "Dictionary", "Tool", "LanguageModel"]
_c = json.load(open("/tmp/comp_ru.json"))
COMP_OUTS = {x["display_name"]: {o["name"]: [t for t in o["types"] if t] for o in x["outputs"]} for x in _c if "error" not in x}
ALL = api("/all")
INDEX = {}
for cat, v in ALL.items():
    if isinstance(v, dict) and cat != "component_display_names":
        for name, obj in v.items():
            if isinstance(obj, dict) and "template" in obj:
                INDEX[name] = obj


def rid():
    return "".join(random.choices(string.ascii_letters + string.digits, k=5))


class Flow:
    def __init__(self):
        self.nodes = {}
        self.node_list = []
        self.edges = []

    def node(self, alias, ctype, fields=None, col=0, row=0):
        obj = copy.deepcopy(INDEX[ctype])
        nid = f"{ctype.split(':')[-1].split('@')[0]}-{rid()}"
        tpl = obj["template"]
        for k, val in (fields or {}).items():
            if k in tpl and isinstance(tpl[k], dict):
                tpl[k]["value"] = val
        # outputs: из интроспекции + широкие типы (для валидации рёбер 1.14)
        outs = COMP_OUTS.get(obj.get("display_name", ""), {})
        live_outs = obj.get("outputs") or []
        if outs and live_outs:
            outs_list = []
            for o in live_outs:
                o = dict(o)
                actual = outs.get(o.get("name"))
                if actual:
                    o["types"] = sorted(set(actual + WIDE))
                    o["selected"] = actual[0]
                outs_list.append(o)
        else:
            outs_list = live_outs or tpl.get("outputs") or []
        tpl["outputs"] = outs_list
        if outs and live_outs:
            obj["outputs"] = outs_list
        code = tpl.get("code", {}).get("value", "")
        if code and outs:
            lines = code.splitlines(keepends=True)
            for j, ln in enumerate(lines):
                nm = re.search(r'name="(\w+)"', ln)
                if "Output(" in ln and nm and nm.group(1) in outs:
                    lit = repr(sorted(set(outs[nm.group(1)] + WIDE)))
                    if "types=" in ln:
                        lines[j] = re.sub(r"types=\[[^\]]*\]", "types=" + lit, ln)
                    elif ln.rstrip().endswith("),"):
                        lines[j] = ln.rstrip()[:-2] + ", types=" + lit + "),\n"
            tpl["code"]["value"] = "".join(lines)
        node = {
            "id": nid,
            "type": "genericNode",
            "position": {"x": col * 460, "y": row * 300},
            "data": {"node": obj, "type": ctype, "id": nid, "showNode": True},
            "selected": False,
            "dragging": False,
            "measured": {"width": 320, "height": 320},
        }
        self.nodes[alias] = (nid, ctype, obj)
        self.node_list.append(node)
        return nid

    def edge(self, src_alias, out_name, dst_alias, field_name):
        snid, stype, sobj = self.nodes[src_alias]
        dnid, dtype, dobj = self.nodes[dst_alias]
        out_types = WIDE
        for o in sobj.get("outputs") or []:
            if isinstance(o, dict) and o.get("name") == out_name and o.get("types"):
                out_types = sorted(set(o["types"]) | set(WIDE))
                break
        tin = dobj["template"].get(field_name)
        in_types = (tin.get("input_types") or tin.get("types") or []) if isinstance(tin, dict) else []
        f_type = tin.get("type") if isinstance(tin, dict) else None
        if f_type is None:
            f_type = "other"
        if not in_types and f_type not in out_types:
            out_types = out_types + [f_type]
        self.edges.append({
            "id": f"{snid}|{out_name}->{dnid}|{field_name}",
            "source": snid,
            "target": dnid,
            "sourceHandle": json.dumps({"dataType": stype, "id": snid, "name": out_name, "output_types": out_types}),
            "targetHandle": json.dumps({"fieldName": field_name, "id": dnid, "inputTypes": in_types, "type": f_type}),
            "data": {
                "sourceHandle": {"dataType": stype, "id": snid, "name": out_name, "output_types": out_types},
                "targetHandle": {"fieldName": field_name, "id": dnid, "inputTypes": in_types, "type": f_type},
            },
            "type": "custom",
            "selected": False,
            "animated": False,
        })


f = Flow()
N, E = f.node, f.edge

CHART_SYS = (
    'Верни СТРОГО JSON спеку графика без пояснений: {"type":"bar|line|pie","title":"...",'
    '"labels":["..."],"series":[{"name":"...","data":[1,2]}]}. Подписи по-русски, данные правдоподобные.'
)
MMD_SYS = "Верни ТОЛЬКО mermaid-код (flowchart TD) без пояснений и без ```-обёртки. Подписи узлов по-русски."
DRAW_SYS = (
    'Верни СТРОГО JSON графа: {"nodes":[{"id":"a","label":"...","shape":"rect|rounded|diamond|ellipse"}],'
    '"edges":[{"from":"a","to":"b","label":"..."}]}. Без пояснений, подписи по-русски.'
)
CHART_SCHEMA = json.dumps({"type": "object", "required": ["type", "series"], "properties": {"type": {"type": "string"}, "series": {"type": "array"}}})
DRAW_SCHEMA = json.dumps({"type": "object", "required": ["nodes", "edges"], "properties": {"nodes": {"type": "array"}, "edges": {"type": "array"}}})

# ── ветка 1: текст → LLM → чарт/диаграммы/озвучка ────
N("ci1", "ChatInput", {"input_value": "Дай отчёт по продажам за неделю"}, 0, 0)
N("router1", "ChatInputRouter", None, 1, 0)
N("guard1", "VeriAgentInputGuard", {"use_judge": False, "use_regex": True}, 2, 0)
N("pii1", "PiiRedact", {"mode": "placeholder"}, 3, 0)
N("llm_c", "TykVLLMModel", {"system_message": CHART_SYS}, 4, 0)
N("llm_m", "TykVLLMModel", {"system_message": MMD_SYS}, 4, 1)
N("llm_d", "TykVLLMModel", {"system_message": DRAW_SYS}, 4, 2)
N("jsv_c", "JsonSchemaValidate", {"schema": CHART_SCHEMA}, 5, 0)
N("jsv_d", "JsonSchemaValidate", {"schema": DRAW_SCHEMA}, 5, 2)
N("chart", "ChartRender", None, 6, 0)
N("mmd", "DiagramRender", {"format": "png"}, 6, 1)
N("drawio", "DrawioDiagram", None, 6, 2)
N("tts", "TtsPiper", None, 6, 3)
N("co1", "ChatOutput", None, 7, 0)
N("co2", "ChatOutput", None, 7, 1)
N("co3", "ChatOutput", None, 7, 2)
N("co4", "ChatOutput", None, 7, 3)
E("ci1", "message", "router1", "message")
E("router1", "query", "guard1", "text")
E("guard1", "guarded", "pii1", "text")
E("pii1", "message", "llm_c", "input_value")
E("pii1", "message", "llm_m", "input_value")
E("pii1", "message", "llm_d", "input_value")
E("llm_c", "text_output", "jsv_c", "payload")
E("llm_d", "text_output", "jsv_d", "payload")
E("jsv_c", "message", "chart", "spec")
E("llm_m", "text_output", "mmd", "diagram_code")
E("jsv_d", "message", "drawio", "diagram_json")
E("llm_c", "text_output", "tts", "text")
E("chart", "message", "co1", "input_value")
E("mmd", "message", "co2", "input_value")
E("drawio", "message", "co3", "input_value")
E("tts", "message", "co4", "input_value")

# ── ветка 2: файл → извлечение → отчёт → согласование → уведомление ────
N("ci2", "ChatInput", {"input_value": "Обработай документ"}, 0, 5)
N("rr", "RequestRouter", None, 1, 5)
N("uf", "UploadedFile", None, 2, 5)
N("der", "DocumentExtractionRouter", None, 3, 5)
N("pdfp", "PDFPlumber", None, 4, 5)
N("docr", "DoclingRemote", {"base_url": "http://docling-serve:5001", "ocr_lang": "en,ru"}, 4, 6)
N("split", "DocumentPageSplitter", None, 5, 5)
N("budget", "ContextBudgetGuard", {"mode": "upload", "prompt": "Контекст отчёта: {doc}", "model_base": "http://127.0.0.1:8081/v1", "window": "32768", "history": "2048", "answer": "4096", "overhead": "2048"}, 6, 5)
N("rd", "WorkspaceRepository", {"mode": "save_markdown"}, 7, 5)
N("parser", "ParserComponent", None, 8, 5)
N("report", "ReportRender", {"format": "pdf"}, 9, 5)
N("hitl", "HitlApprove", {"timeout_seconds": 120}, 10, 5)
N("notify", "Notify", {"channel": "email", "target": "it@example.local", "subject": "Отчёт готов"}, 11, 5)
N("co5", "ChatOutput", None, 12, 5)
E("ci2", "message", "rr", "chat_message")
E("rr", "upload", "uf", "file_path")
E("uf", "file_path_out", "der", "file_path")
E("der", "pdfplumber", "pdfp", "file_path")
E("der", "docling", "docr", "input_files")
E("pdfp", "data", "split", "file_path")
E("split", "parts", "budget", "exported")
E("budget", "accepted", "parser", "input_data")
E("parser", "parsed_text", "report", "data")
E("report", "message", "hitl", "question")
E("hitl", "message", "notify", "body")
E("notify", "message", "co5", "input_value")

# ── ветка 3: аудио ────
N("ci3", "ChatInput", {"input_value": "аудио-запрос"}, 0, 8)
N("stt", "STTWhisper", None, 1, 8)
N("nothink", "ext:cib:CIBNoThinkLLMComponent@extra", None, 2, 8)
N("co6", "ChatOutput", None, 3, 8)
E("ci3", "message", "stt", "audio_input")
E("stt", "text", "nothink", "input_value")
E("nothink", "text_output", "co6", "input_value")

# ── ветка 4: веб/RAG ────
N("ci4", "ChatInput", {"input_value": "найди новости про ИИ в РФ"}, 0, 9)
N("mcp_s", "ext:cib:MCPInternetSearch@extra", None, 1, 9)
N("mcp_f", "ext:cib:MCPFetchURL@extra", None, 2, 9)
N("cib1", "ext:cib:CIBCustomvLLMModelComponent@extra", None, 3, 9)
N("ground", "VeriAgentGroundingGuard", {"use_judge": False, "use_overlap": True}, 4, 9)
N("co7", "ChatOutput", None, 5, 9)
E("ci4", "message", "mcp_s", "query")
E("ci4", "message", "mcp_f", "url")
E("ci4", "message", "cib1", "input_value")
E("cib1", "text_output", "ground", "answer")
E("ci4", "message", "ground", "context")
E("ground", "verdict", "co7", "input_value")

# ── ветка 5: Agent + Tool Guard ────
N("ci5", "ChatInput", {"input_value": "посчитай 2+2"}, 0, 11)
N("calc", "SearXNGTool", None, 1, 11)
N("tguard", "VeriAgentToolGuard", {"use_scan": True}, 2, 11)
N("agent", "Agent", None, 3, 11)
N("co8", "ChatOutput", None, 4, 11)
E("calc", "result_tool", "tguard", "inner_tool")
E("tguard", "tool", "agent", "tools")
E("llm_c", "model_output", "agent", "model")
E("ci5", "message", "agent", "input_value")
E("agent", "response", "co8", "input_value")

# ── ветка 6: mobile tools + EPA REST ────
N("ci6", "ChatInput", {"input_value": "фронтенд-тулза"}, 0, 12)
N("ftl", "FrontendToolsLLM", None, 1, 12)
N("co9", "ChatOutput", None, 2, 12)
N("epa", "EpaRestCall", {"url": "https://epa.example.local/api/ping", "method": "GET"}, 1, 13)
N("co10", "ChatOutput", None, 2, 13)
E("ci6", "message", "ftl", "input_value")
E("ftl", "text_output", "co9", "input_value")
E("epa", "text", "co10", "input_value")

used = {c for _, c, _ in f.nodes.values()}
custom = {k for k in INDEX if k in {"ChatInputRouter", "RequestRouter", "UploadedFile", "VeriAgentInputGuard", "ContextBudgetGuard", "TykVLLMModel", "JsonSchemaValidate", "ChartRender", "DiagramRender", "DrawioDiagram", "TtsPiper", "DocumentExtractionRouter", "PDFPlumber", "DoclingRemote", "DocumentPageSplitter", "WorkspaceRepository", "ParserComponent", "ReportRender", "HitlApprove", "Notify", "MCPInternetSearch", "MCPFetchURL", "VeriAgentGroundingGuard", "VeriAgentToolGuard", "CIBCustomvLLMModel", "CIBNoThinkLLM", "FrontendToolsLLM", "EpaRestCall", "STTWhisper"} or k.startswith("ext:cib:")}
print("покрыто кастомных:", len(used & custom), "из", len(custom), "; не хватает:", sorted(custom - used))

NOTES = json.load(open("/tmp/notes.json"))
for i, (x, y, w, h, text) in enumerate(NOTES):
    f.node_list.append({
        "id": f"Note-showcase-{i}", "type": "noteNode", "position": {"x": x, "y": y},
        "data": {"type": "note", "id": f"Note-showcase-{i}", "node": {"template": {"text": text, "font_size": 16, "_type": "note"}}, "width": w, "height": h, "label": ""},
        "selected": False, "dragging": False, "measured": {"width": w, "height": h},
    })

flow = {
    "name": "ВСЕ-КОМПОНЕНТЫ (витрина astra25)",
    "description": "Демонстрация всех кастомных компонентов: текст/файл/аудио/веб/agent/mobile ветки.",
    "data": {"nodes": f.node_list, "edges": f.edges, "viewport": {"x": 40, "y": 40, "zoom": 0.3}},
}
res_dump = open("/tmp/flow_built.json", "w")
import json as _j
_j.dump(flow, res_dump)
res_dump.close()
res = api("/flows/", flow)
print("flow_id:", res["id"], "| узлов:", len(f.node_list), "| связей:", len(f.edges))
