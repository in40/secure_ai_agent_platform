#!/usr/bin/env python3
"""Витрина astra25, разделённая на 3 flow (один ChatInput на flow):
1 — текст (LLM → чарт/mermaid/drawio/TTS);
2 — документ (извлечение → отчёт → HITL → Notify);
3 — аудио (активная) + веб/agent/mobile (спящие, подключаются перемычкой)."""
import copy
import json
import random
import string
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
        tin = dobj["template"].get(field_name)
        in_types = (tin.get("input_types") or tin.get("types") or []) if isinstance(tin, dict) else []
        f_type = tin.get("type") if isinstance(tin, dict) else None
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

    def notes(self, notes):
        for i, (x, y, w, h, text) in enumerate(notes):
            self.node_list.append({
                "id": f"Note-{rid()}", "type": "noteNode", "position": {"x": x, "y": y},
                "data": {"type": "note", "id": f"Note-{i}", "node": {
                    "template": {"text": {"type": "str", "value": text, "note": True, "show": True, "name": "text", "display_name": ""}, "_type": "note"},
                    "description": text, "display_name": ""},
                    "width": w, "height": h, "label": ""},
                "selected": False, "dragging": False, "measured": {"width": w, "height": h},
            })

    def fix_selected(self):
        """selected выхода = тип, принимаемый ВСЕМИ целевыми полями (иначе run-API падает после канонизации UI)."""
        PRIO = ["Message", "LanguageModel", "Tool", "Data", "JSON", "Str", "Text", "Dictionary"]
        by_alias = {"DataFrame": "Data", "Table": "Data"}
        tgt = {}
        for e in self.edges:
            sh = json.loads(e["sourceHandle"])
            th = json.loads(e["targetHandle"])
            dn = next(n for n in self.node_list if n["id"] == e["target"])
            fld = dn["data"]["node"]["template"].get(th["fieldName"], {})
            it = set(fld.get("input_types") or [])
            it |= {by_alias.get(t, t) for t in list(it)}
            tgt.setdefault((e["source"], sh["name"]), []).append(it)
        for (nid, oname), its in tgt.items():
            node = next(n for n in self.node_list if n["id"] == nid)
            if node.get("type") == "noteNode":
                continue
            common = set.intersection(*its) if its else set()
            outs = node["data"]["node"].get("outputs") or []
            o = next((x for x in outs if x.get("name") == oname), None)
            if not o:
                continue
            cand = [t for t in PRIO if t in common and t in (o.get("types") or [])]
            if cand and o.get("selected") != cand[0]:
                o["selected"] = cand[0]
                for e in self.edges:
                    sh = json.loads(e["sourceHandle"])
                    if e["source"] == nid and sh["name"] == oname:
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


CHART_SYS = (
    'Верни СТРОГО JSON спеку графика без пояснений: {"type":"bar|line|pie","title":"...",'
    '"labels":["..."],"series":[{"name":"...","data":[1,2]}]}. Подписи по-русски, данные правдоподобные.'
)
MMD_SYS = "Верни ТОЛЬКО mermaid-код (flowchart TD) без пояснений и без ```-обёртки. Подписи узлов по-русски."
DRAW_SYS = (
    'Верни СТРОГО JSON графа: {"nodes":[{"id":"a","label":"...","shape":"rect|rounded|diamond|ellipse"}],'
    '"edges":[{"from":"a","to":"b","label":"..."}]}. Без пояснений, подписи по-русски.'
)
REPORT_SYS = "Составь краткий текстовый отчёт по данным сообщения (2-4 предложения, по-русски). Без markdown-заголовков."
CHART_SCHEMA = json.dumps({"type": "object", "required": ["type", "series"], "properties": {"type": {"type": "string"}, "series": {"type": "array"}}})
DRAW_SCHEMA = json.dumps({"type": "object", "required": ["nodes", "edges"], "properties": {"nodes": {"type": "array"}, "edges": {"type": "array"}}})


def branch_text(f):
    N, E = f.node, f.edge
    N("ci", "ChatInput", {"input_value": "Дай отчёт по продажам за неделю (ключевые слова: график / mermaid / drawio / озвучка)"}, 0, 0)
    N("router1", "ChatInputRouter", None, 1, 0)
    N("guard1", "VeriAgentInputGuard", {"use_judge": False, "use_regex": True}, 2, 0)
    N("pii1", "PiiRedact", {"mode": "placeholder"}, 3, 0)
    N("kr", "KeywordRouter", None, 4, 0)
    N("llm_c", "TykVLLMModel", {"system_message": CHART_SYS}, 5, 0)
    N("llm_m", "TykVLLMModel", {"system_message": MMD_SYS}, 5, 1)
    N("llm_d", "TykVLLMModel", {"system_message": DRAW_SYS}, 5, 2)
    N("llm_t", "TykVLLMModel", {"system_message": REPORT_SYS}, 5, 3)
    N("llm_txt", "TykVLLMModel", {"system_message": REPORT_SYS}, 5, 4)
    N("jsv_c", "JsonSchemaValidate", {"schema": CHART_SCHEMA}, 6, 0)
    N("jsv_d", "JsonSchemaValidate", {"schema": DRAW_SCHEMA}, 6, 2)
    N("chart", "ChartRender", None, 7, 0)
    N("mmd", "DiagramRender", {"format": "png"}, 7, 1)
    N("drawio", "DrawioDiagram", None, 7, 2)
    N("tts", "TtsPiper", None, 7, 3)
    N("co1", "ChatOutput", None, 8, 0)
    N("co2", "ChatOutput", None, 8, 1)
    N("co3", "ChatOutput", None, 8, 2)
    N("co4", "ChatOutput", None, 8, 3)
    N("co5", "ChatOutput", None, 8, 4)
    E("ci", "message", "router1", "message")
    E("router1", "query", "guard1", "text")
    E("guard1", "guarded", "pii1", "text")
    E("pii1", "message", "kr", "message")
    E("kr", "chart", "llm_c", "input_value")
    E("kr", "diagram", "llm_m", "input_value")
    E("kr", "drawio", "llm_d", "input_value")
    E("kr", "tts", "llm_t", "input_value")
    E("kr", "text", "llm_txt", "input_value")
    E("llm_c", "text_output", "jsv_c", "payload")
    E("llm_d", "text_output", "jsv_d", "payload")
    E("jsv_c", "message", "chart", "spec")
    E("llm_m", "text_output", "mmd", "diagram_code")
    E("jsv_d", "message", "drawio", "diagram_json")
    E("llm_t", "text_output", "tts", "text")
    E("llm_txt", "text_output", "co5", "input_value")
    E("chart", "message", "co1", "input_value")
    E("mmd", "message", "co2", "input_value")
    E("drawio", "message", "co3", "input_value")
    E("tts", "message", "co4", "input_value")


def branch_doc(f):
    N, E = f.node, f.edge
    N("ci", "ChatInput", {"input_value": "Обработай приложенный документ"}, 0, 0)
    N("rr", "RequestRouter", None, 1, 0)
    N("uf", "UploadedFile", None, 2, 0)
    N("der", "DocumentExtractionRouter", None, 3, 0)
    N("pdfp", "PDFPlumber", None, 4, 0)
    N("docr", "DoclingRemote", {"base_url": "http://docling-serve:5001", "ocr_lang": "en,ru"}, 4, 1)
    N("split", "DocumentPageSplitter", None, 5, 0)
    N("budget", "ContextBudgetGuard", {"mode": "upload", "prompt": "Контекст отчёта: {doc}", "model_base": "http://127.0.0.1:8081/v1", "window": "32768", "history": "2048", "answer": "4096", "overhead": "2048"}, 6, 0)
    N("rd", "WorkspaceRepository", {"mode": "save_markdown"}, 7, 0)
    N("parser", "ParserComponent", None, 8, 0)
    N("report", "ReportRender", {"format": "pdf"}, 9, 0)
    N("hitl", "HitlApprove", {"timeout_seconds": 120}, 10, 0)
    N("notify", "Notify", {"channel": "email", "target": "it@example.local", "subject": "Отчёт готов"}, 11, 0)
    N("co", "ChatOutput", None, 12, 0)
    E("ci", "message", "rr", "chat_message")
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
    E("notify", "message", "co", "input_value")


def branch_audio(f):
    N, E = f.node, f.edge
    N("ci", "ChatInput", {"input_value": "аудио-запрос (прикрепите wav/mp3)"}, 0, 0)
    N("stt", "STTWhisper", None, 1, 0)
    N("nothink", "ext:cib:CIBNoThinkLLMComponent@extra", None, 2, 0)
    N("co1", "ChatOutput", None, 3, 0)
    E("ci", "message", "stt", "audio_input")
    E("stt", "text", "nothink", "input_value")
    E("nothink", "text_output", "co1", "input_value")


def branch_web(f):
    N, E = f.node, f.edge
    N("ci", "ChatInput", {"input_value": "найди новости про ИИ в РФ"}, 0, 0)
    N("mcp_s", "ext:cib:MCPInternetSearch@extra", None, 1, 0)
    N("mcp_f", "ext:cib:MCPFetchURL@extra", None, 2, 0)
    N("cib1", "ext:cib:CIBCustomvLLMModelComponent@extra", None, 3, 0)
    N("ground", "VeriAgentGroundingGuard", {"use_judge": False, "use_overlap": True}, 4, 0)
    N("co1", "ChatOutput", None, 5, 0)
    E("ci", "message", "mcp_s", "query")
    E("ci", "message", "mcp_f", "url")
    E("ci", "message", "cib1", "input_value")
    E("ci", "message", "ground", "context")
    E("cib1", "text_output", "ground", "answer")
    E("ground", "grounded_answer", "co1", "input_value")


def branch_agent(f):
    N, E = f.node, f.edge
    N("ci", "ChatInput", {"input_value": "посчитай 2+2"}, 0, 0)
    N("tyk_m", "TykVLLMModel", None, 1, 0)
    # у TykVLLM выходы group_outputs — handle рендерится только для selected_output
    next(n for n in f.node_list if n["id"] == f.nodes["tyk_m"][0])["data"]["selected_output"] = "model_output"
    N("calc", "SearXNGTool", None, 1, 1)
    N("tguard", "VeriAgentToolGuard", {"use_scan": True}, 2, 1)
    N("agent", "Agent", None, 3, 0)
    N("co1", "ChatOutput", None, 4, 0)
    E("ci", "message", "agent", "input_value")
    E("tyk_m", "model_output", "agent", "model")
    E("calc", "result_tool", "tguard", "inner_tool")
    E("tguard", "tool", "agent", "tools")
    E("agent", "response", "co1", "input_value")


def branch_mobile(f):
    N, E = f.node, f.edge
    N("ci", "ChatInput", {"input_value": "https://epa.example.local/api/ping"}, 0, 0)
    N("ftl", "FrontendToolsLLM", None, 1, 0)
    N("co1", "ChatOutput", None, 2, 0)
    N("epa", "EpaRestCall", {"url": "https://epa.example.local/api/ping", "method": "GET", "auth_mode": "none"}, 1, 1)
    N("co2", "ChatOutput", None, 2, 1)
    E("ci", "message", "ftl", "input_value")
    E("ftl", "text_output", "co1", "input_value")
    E("ci", "message", "epa", "url")
    E("epa", "text", "co2", "input_value")


NOTE1 = [[-560, -260, 700, 560,
"## ВИТРИНА-1: ТЕКСТ\nОткрыть Playground (▶) и отправить сообщение (или run-API: `POST /api/v1/run/<flow_id>`, `x-api-key`, `{\"input_value\": \"...\", \"session_id\": \"test\"}`).\n\n"
"Конвейер: ChatInput → ChatInput Router → VeriAgent Input Guard (regex-скан промпт-инъекций) → PII Redact (РФ) → **Keyword Router** — дальше выполняется ТОЛЬКО одна ветка по ключевым словам сообщения (env VLLM__API_BASE/VLLM_API_KEY):\n"
"• «график/чарт/chart» → JSON-спека → **график PNG** (Chart Render)\n• «mermaid/схема/процесс» → **mermaid PNG** (Diagram Render)\n• «drawio/draw» → JSON-граф → **.drawio** (Diagram Draw.io)\n• «озвуч/голос/аудио/tts» → отчёт → **wav** (TTS Piper ru)\n• без ключевых слов → **текстовый отчёт**\n\n"
"Ожидания: валидный JSON проходит валидатор, невалидный — возвращается как текст ошибки. Без Tyk (env не задан/сервис недоступен) узлы TYK вернут человекочитаемую ошибку — это проверка error-контракта."]]

NOTE2 = [[-560, -200, 700, 560,
"## ВИТРИНА-2: ДОКУМЕНТ\nВ Playground прикрепить PDF/DOCX (скрепка) и отправить. Либо run-API с upload.\n\n"
"Конвейер: Request Router (есть вложение?) → Uploaded File → Document Extraction Router (PDF→PDFPlumber, прочее→Docling Remote, нужен docling-serve:5001) → Document Page Splitter → Context Budget Guard (окно модели, env через model_base) → Parser → Report Render (PDF-отчёт) → **HITL Approve**: открыть `/approvals/` (ключ `HITL__KEY`), одобрить — flow продолжится → Notify (env `NOTIFY__SMTP_*`) → Chat Output.\n\n"
"Read Document — отдельное демо save/load workspace (вход `exported` скрыт в read-режиме, поэтому не подключён). Без docling-serve/SMTP ветка падает на первом внешнем узле с понятной ошибкой."]]

NOTE3 = [[-560, -200, 700, 420,
"## ВИТРИНА-3: АУДИО\nВ Playground прикрепить **wav/mp3** (скрепка) и отправить — либо run-API с upload.\n\n"
"Конвейер: ChatInput → STT Whisper (standalone-контейнер `stt`) → CIB NoThink LLM (Tyk, env VLLM__*) → текстовый ответ.\n\n"
"Без прикреплённого аудио STT вернёт человекочитаемую ошибку «Аудиофайл не найден» — это error-контракт."]]

NOTE4 = [[-560, -200, 700, 460,
"## ВИТРИНА-4: ВЕБ/RAG\nТекстовое сообщение, напр. «найди новости про ИИ в РФ».\n\n"
"Конвейер: ChatInput → MCP Internet Search (Query) + MCP Fetch URL (URL) + CIB Custom vLLM (Input) → VeriAgent Grounding Guard (answer+context, overlap-проверка) → grounded_answer.\n\n"
"Нужны env `MCP__API_BASE` + EPA. Без них — понятная ошибка «MCP_API_BASE не задан» (error-контракт)."]]

NOTE6 = [[-560, -200, 700, 460,
"## ВИТРИНА-6: AGENT\nСообщение, напр. «посчитай 2+2».\n\n"
"Конвейер: ChatInput → Agent (Input); модель — TYK vLLM (Model Output → Language Model); тулза SearXNG под VeriAgent Tool Guard (подпись Ed25519, env `VERIAGENT_SIGNING_KEY`) → Agent (Tools) → response → Chat Output.\n\n"
"Без `VERIAGENT_SIGNING_KEY` Tool Guard вернёт понятную ошибку."]]

NOTE5 = [[-560, -200, 700, 460,
"## ВИТРИНА-5: MOBILE + EPA\nДемо клиентских контрактов — обе ветки выполняются на каждое сообщение и завершаются **ожидаемыми explanatory-ошибками** (это и есть демонстрация, flow при этом не падает).\n\n"
"**Frontend Tools LLM:** нужен клиент, объявляющий tools в запросе (mobile-контракт). В Playground вернёт сообщение с текстом ошибки контракта.\n\n"
"**EPA REST Call:** URL подаётся текстом сообщения (в поле ввода уже стоит демо-URL `https://epa.example.local/api/ping` — не существует, будет понятная сетевая ошибка). Отправьте свой URL текстом — с реальным EPA (env EPA__*) вернёт тело ответа."]]

import sys
want = set(sys.argv[1:]) or {"text", "doc", "audio", "web", "mobile", "agent"}
ids = {}
if "text" in want:
    f1 = Flow(); branch_text(f1); f1.notes(NOTE1); ids["text"] = f1.post("ВИТРИНА-1 ТЕКСТ (astra25)", "LLM → чарт/mermaid/drawio/TTS: Tyk vLLM, JSON-валидация, PII, guard, диаграммы, озвучка.")
if "doc" in want:
    f2 = Flow(); branch_doc(f2); f2.notes(NOTE2); ids["doc"] = f2.post("ВИТРИНА-2 ДОКУМЕНТ (astra25)", "Файл → извлечение (PDFPlumber/Docling) → split → budget → parser → PDF-отчёт → HITL → Notify.")
if "audio" in want:
    f3 = Flow(); branch_audio(f3); f3.notes(NOTE3); ids["audio"] = f3.post("ВИТРИНА-3 АУДИО (astra25)", "wav/mp3 → STT Whisper → CIB NoThink LLM.")
if "web" in want:
    f4 = Flow(); branch_web(f4); f4.notes(NOTE4); ids["web"] = f4.post("ВИТРИНА-4 ВЕБ (astra25)", "MCP search/fetch + CIB vLLM + VeriAgent Grounding Guard.")
if "mobile" in want:
    f5 = Flow(); branch_mobile(f5); f5.notes(NOTE5); ids["mobile"] = f5.post("ВИТРИНА-5 MOBILE+EPA (astra25)", "Контракты: frontend tools (клиент с tools) и EPA REST (демо-URL) — ожидаемые ошибки.")
if "agent" in want:
    f6 = Flow(); branch_agent(f6); f6.notes(NOTE6); ids["agent"] = f6.post("ВИТРИНА-6 AGENT (astra25)", "Agent + Tyk модель + тулза SearXNG под VeriAgent Tool Guard.")
print(json.dumps(ids))
