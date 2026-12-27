import re
for d in ("/home/sorokin/crawler/langflow-v2-114", "/home/sorokin/crawler/langflow-v2"):
    for n in ("chart_render_component","diagram_render_component","drawio_diagram_component","report_render_component","tts_piper_component"):
        p = f"{d}/custom_components/{n}.py"
        try:
            s = open(p).read()
        except FileNotFoundError:
            continue
        new = s.replace('out = root / "data" / (f"flow-{flow_id}"', 'out = root / (f"flow-{flow_id}"')
        if new != s:
            compile(new, p, "exec")
            open(p, "w").write(new)
            print("ok", d, n)
