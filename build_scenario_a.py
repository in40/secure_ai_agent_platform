#!/usr/bin/env python3
"""СЦЕНАРИЙ A: копилот совещаний — линейный конвейер (без условных веток).

текст/АУДИО → MeetingIngest(STT) → Input Guard → PII Redact → LLM(JSON) →
Schema Validate → 4× JSON Extract → {PDF служебка, график PNG, .drawio, TTS wav} →
HITL → Notify. Каждый артефакт — свой ChatOutput (run-API вернёт все).
"""
import copy
import json
import random
import string
import sys
import urllib.request

BASE = "http://127.0.0.1:7861/api/v1"
TOKEN = open("/tmp/lftok").read().strip()


def api(path, data=None, method=None):
    req = urllib.request.Request(
        BASE + path,
        data=json.dumps(data).encode() if data is not None else None,
        headers={"Authorization": f"Bearer {TOKEN}", "Content-Type": "application/json"},
        method=method or ("POST" if data is not None else "GET"),
    )
    return json.loads(urllib.request.urlopen(req).read())


WIDE = ["Data", "Message", "Str", "Text", "JSON", "Dictionary", "Tool", "LanguageModel"]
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
        if not tpl.get("outputs"):
            tpl["outputs"] = obj.get("outputs") or []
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
                out_types = o["types"]
                break
        f = dobj["template"].get(field_name) or {}
        f_type = f.get("type") or "str"
        in_types = f.get("input_types") or [f_type]
        if f.get("type") == "handle":
            in_types = f.get("input_types") or WIDE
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

    def notes(self, notes):
        for i, (x, y, w, h, text) in enumerate(notes):
            self.node_list.append({
                "id": f"Note-{rid()}", "type": "noteNode", "position": {"x": x, "y": y},
                "data": {"type": "note", "id": f"Note-{i}", "node": {
                    "template": {"text": {"type": "str", "value": text, "note": True, "show": True, "name": "text", "display_name": ""}, "_type": "note"},
                    "description": text, "display_name": ""},
                    "width": w, "height": h, "label": ""},
                "selected": False, "dragging": False,
                "measured": {"width": w, "height": h},
            })

    def fix_selected(self):
        PRIO = ["Message", "LanguageModel", "Tool", "Data", "JSON", "Str", "Text", "Dictionary"]
        tgt = {}
        for e in self.edges:
            sh = json.loads(e["sourceHandle"])
            th = json.loads(e["targetHandle"])
            dn = next(n for n in self.node_list if n["id"] == e["target"])
            fld = dn["data"]["node"]["template"].get(th["fieldName"], {})
            for t in (fld.get("input_types") or [fld.get("type") or "str"]):
                tgt.setdefault((sh["id"], sh["name"]), set()).add(t)
        for n in self.node_list:
            node = n["data"].get("node") or {}
            for o in node.get("outputs") or []:
                key = (n["id"], o.get("name"))
                if key not in tgt:
                    continue
                common = set(o.get("types") or []) & tgt[key]
                cand = [t for t in PRIO if t in common]
                if cand and o.get("selected") != cand[0]:
                    o["selected"] = cand[0]
                    for e in self.edges:
                        sh = json.loads(e["sourceHandle"])
                        if e["source"] == n["id"] and sh["name"] == o.get("name"):
                            sh["output_types"] = [cand[0]]
                            e["sourceHandle"] = json.dumps(sh)
                            e["data"]["sourceHandle"] = sh

    def post(self, name, desc):
        self.fix_selected()
        flow = {
            "name": name,
            "description": desc,
            "data": {"nodes": self.node_list, "edges": self.edges, "viewport": {"x": 40, "y": 40, "zoom": 0.4}},
        }
        res = api("/flows/", flow)
        print(f"{name}: {res['id']} | узлов {len(self.node_list)}, связей {len(self.edges)}")
        return res["id"]


SYS_PROMPT = (
    "Ты — секретарь проектного комитета. По протоколу совещания верни СТРОГО один JSON без пояснений и без ```:\n"
    '{"participants":["ФИО"],'
    '"decisions":["решение"],'
    '"tasks":[{"title":"задача","owner":"ФИО","due":"ГГГГ-ММ-ДД","status":"new"}],'
    '"summary":"2-3 предложения итога для голосового отчёта",\n'
    '"memo":"<h1>Служебная записка</h1><p>...</p><table><tr><td>...</td></tr></table>",'
    '"chart":{"type":"bar","title":"Задачи по ответственным","labels":["ФИО"],"series":[{"name":"задач","data":[1]}]},\n'
    '"drawio":{"nodes":[{"id":"n1","label":"этап","shape":"rounded"}],"edges":[{"from":"n1","to":"n2"}]}}\n'
    "Правила: только факты из протокола; даты ISO-8601; tasks — каждая отдельным пунктом; "
    "chart.labels = ответственные, series.data = число задач; в drawio 4-8 узлов последовательности работ; "
    "memo — HTML служебной записки с таблицей задач (теги h1,h2,p,b,table,tr,td,th)."
)

SCHEMA = json.dumps({
    "type": "object",
    "required": ["participants", "decisions", "tasks", "summary", "memo", "chart", "drawio"],
    "properties": {
        "tasks": {"type": "array", "minItems": 1,
                  "items": {"type": "object", "required": ["title", "owner", "due"]}},
        "chart": {"type": "object", "required": ["type", "series"]},
        "drawio": {"type": "object", "required": ["nodes", "edges"]},
    },
})

f = Flow()
N, E = f.node, f.edge
N("ci", "ChatInput", {"input_value": "Вставьте протокол совещания или отправьте АУДИО:<файл> после загрузки wav"}, 0, 0)
N("router", "ChatInputRouter", None, 1, 0)
N("ingest", "MeetingIngest", None, 2, 0)
N("guard", "VeriAgentInputGuard", {"use_judge": False, "use_regex": True}, 3, 0)
N("tts_proto", "TtsPiper", None, 4, 5)
N("ingest2", "MeetingIngest", None, 5, 5)
N("pii", "PiiRedact", {"mode": "placeholder"}, 6, 0)
N("llm", "TykVLLMModel", {"system_message": SYS_PROMPT, "max_tokens": 4000}, 7, 0)
N("val", "JsonSchemaValidate", {"schema": SCHEMA}, 8, 0)
N("ex_chart", "JsonExtract", {"path": "chart"}, 9, 0)
N("ex_drawio", "JsonExtract", {"path": "drawio"}, 9, 1)
N("ex_sum", "JsonExtract", {"path": "summary"}, 9, 2)
N("ex_memo", "JsonExtract", {"path": "memo"}, 9, 3)
N("chart", "ChartRender", None, 10, 0)
N("drawio", "DrawioDiagram", None, 10, 1)
N("tts", "TtsPiper", None, 10, 2)
N("report", "ReportRender", {"format": "pdf"}, 10, 3)
N("hitl", "HitlApprove", {"timeout_seconds": 240, "question": "Согласовать рассылку служебной записки по итогам совещания?"}, 11, 3)
N("notify", "Notify", {"channel": "email", "target": "it-committee@example.local", "subject": "Совещание: служебка согласована"}, 12, 3)
N("co_in", "ChatOutput", {"sender_name": "ВХОД (текст/STT)"}, 3, 6)
N("d2g", "DataToText", None, 4, 7)
N("co_guard", "ChatOutput", {"sender_name": "ЗАЩИТА ОТ ИНЪЕКЦИЙ"}, 5, 7)
N("d2p", "DataToText", None, 6, 6)
N("co_pii", "ChatOutput", {"sender_name": "PII-ЗАМЕТКИ"}, 7, 6)
N("co_wav1", "ChatOutput", {"sender_name": "ОЗВУЧКА ПРОТОКОЛА"}, 5, 4)
N("co_stt", "ChatOutput", {"sender_name": "РАСПОЗНАНО (STT)"}, 6, 4)
N("co_json", "ChatOutput", {"sender_name": "JSON ПРОТОКОЛА (валидирован)"}, 9, 4)
N("co_chart", "ChatOutput", {"sender_name": "ГРАФИК ЗАДАЧ"}, 11, 0)
N("co_drawio", "ChatOutput", {"sender_name": "СХЕМА DRAW.IO"}, 11, 1)
N("co_tts", "ChatOutput", {"sender_name": "ОЗВУЧКА ИТОГА"}, 11, 2)
N("co_doc", "ChatOutput", {"sender_name": "СЛУЖЕБНАЯ ЗАПИСКА"}, 11, 4)
N("co_hitl", "ChatOutput", {"sender_name": "СОГЛАСОВАНИЕ"}, 12, 4)
N("co_notify", "ChatOutput", {"sender_name": "РАССЫЛКА"}, 13, 3)

E("ci", "message", "router", "message")
E("router", "query", "ingest", "text")
E("ingest", "message", "guard", "text")
E("ingest", "message", "co_in", "input_value")
E("guard", "guarded", "tts_proto", "text")
E("tts_proto", "message", "ingest2", "text")
E("tts_proto", "message", "co_wav1", "input_value")
E("ingest2", "message", "pii", "text")
E("ingest2", "message", "co_stt", "input_value")
E("guard", "verdict", "d2g", "value")
E("d2g", "message", "co_guard", "input_value")
E("pii", "message", "llm", "input_value")
E("pii", "report", "d2p", "value")
E("d2p", "message", "co_pii", "input_value")
E("llm", "text_output", "val", "payload")
E("val", "message", "ex_chart", "payload")
E("val", "message", "ex_drawio", "payload")
E("val", "message", "ex_sum", "payload")
E("val", "message", "ex_memo", "payload")
E("val", "message", "co_json", "input_value")
E("ex_chart", "message", "chart", "spec")
E("ex_drawio", "message", "drawio", "diagram_json")
E("ex_sum", "message", "tts", "text")
E("ex_memo", "message", "report", "data")
E("chart", "message", "co_chart", "input_value")
E("drawio", "message", "co_drawio", "input_value")
E("tts", "message", "co_tts", "input_value")
E("report", "message", "co_doc", "input_value")
E("report", "message", "hitl", "question")
E("hitl", "message", "notify", "body")
E("hitl", "message", "co_hitl", "input_value")
E("notify", "message", "co_notify", "input_value")

NOTE = [[-620, -320, 760, 620,
"## СЦЕНАРИЙ A: КОПИЛОТ СОВЕЩАНИЙ\n"
"UI-страница: `/demo/`. Либо run-API: `POST /api/v1/run/<flow_id>`, `x-api-key`.\n\n"
"Конвейер (линейный, без условных веток):\n"
"1. ChatInput → ChatInput Router → **Meeting Ingest**: текст как есть; «АУДИО:<файл>» → расшифровка faster-whisper (файл грузится страницей через /files/upload).\n"
"2. **VeriAgent Input Guard** (regex-скан инъекций) → **PII Redact** (телефон/паспорт/карта/email → плейсхолдеры).\n"
"3. **TYK vLLM** → единый JSON (участники/решения/задачи/summary/memo-HTML/chart/drawio) → **JSON Schema Validate**.\n"
"4. Веер из валидного JSON (JSON Extract по путям): **служебка PDF** + **график задач PNG** + **схема .drawio** + **озвучка summary (wav)**.\n"
"5. Служебка → **HITL Approve** (страница /approvals/, 240 с) → **Notify** (email; без SMTP вернёт понятную ошибку — error-контракт).\n\n"
"Каждая стадия — отдельный ChatOutput, страница рендерит их таймлайном."]]
f.notes(NOTE)

fid = f.post("СЦЕНАРИЙ A: КОПИЛОТ СОВЕЩАНИЙ", "Протокол совещания → guard/PII → JSON → PDF/график/drawio/озвучка → HITL → Notify.")
print(json.dumps({"a": fid}))
