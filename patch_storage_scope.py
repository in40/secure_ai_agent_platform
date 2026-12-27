import re

NAMES = ("chart_render_component", "diagram_render_component", "drawio_diagram_component",
         "report_render_component", "tts_piper_component")

for d in ("/home/sorokin/crawler/langflow-v2-114", "/home/sorokin/crawler/langflow-v2"):
    for n in NAMES:
        p = f"{d}/custom_components/{n}.py"
        try:
            s = open(p).read()
        except FileNotFoundError:
            continue
        changed = False
        # 1) каталог data/flow-{id} (требование storage_service)
        new = re.sub(r'out = root / "data" / \(str\(flow_id\) if flow_id else ("[a-z]+")\)',
                     r'out = root / "data" / (f"flow-{flow_id}" if flow_id else \1)', s)
        if new != s:
            s = new
            changed = True
        # 2) путь для API: {flow_id}/{name} без префикса flow-
        new = s.replace('files=[f"{path.parent.name}/{path.name}"],',
                        'files=[f"{path.parent.name.removeprefix(\'flow-\')}/{path.name}"],')
        if new != s:
            s = new
            changed = True
        if changed:
            compile(s, p, "exec")
            open(p, "w").write(s)
            print("patched:", d.split("-")[-1], n)
        else:
            print("no change:", p)
