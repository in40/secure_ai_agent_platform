NEW_HELPER = '''def _fix_direction(code: str) -> str:
    """mmdr требует direction токеном из TD/TB/BT/LR/RL и один оператор на строку.
    LLM часто сливает всё в одну строку — разрезаем."""
    ok = {"TD", "TB", "BT", "LR", "RL"}
    out: list[str] = []
    seen_head = False
    for ln in code.splitlines():
        s = ln.strip()
        m = re.match(r"^(flowchart|graph)(?:-v2|-gen)?\\s+(\\S+)(.*)$", s)
        if m and not seen_head:
            tok = m.group(2).upper()
            rest = m.group(3).strip()
            out.append(f"{m.group(1)} {tok if tok in ok else 'TD'}")
            if rest:
                rest = re.sub(r"\\s+(?=[A-Za-z0-9_]+\\[)", "\\n", rest)
                rest = re.sub(r"\\s+(?=[A-Za-z0-9_]+\\s*-+>)", "\\n", rest)
                rest = re.sub(r"\\s+(?=end\\s*$)", "\\n", rest)
                out.extend(x.strip() for x in rest.splitlines() if x.strip())
            seen_head = True
            continue
        m2 = re.match(r"^(\\s*)direction\\s+(\\S+)\\s*$", ln)
        if m2 and m2.group(2).upper() not in ok:
            out.append(f"{m2.group(1)}direction TD")
            continue
        out.append(ln)
    return "\\n".join(out)

'''

for p in ("/home/sorokin/crawler/langflow-v2-114/custom_components/diagram_render_component.py",
          "/home/sorokin/crawler/langflow-v2/custom_components/diagram_render_component.py"):
    s = open(p).read()
    i = s.find("def _fix_direction")
    assert i >= 0, p
    j = s.index("class ", i)
    s = s[:i] + NEW_HELPER + "\n" + s[j:]
    compile(s, p, "exec")
    open(p, "w").write(s)
    print("rewritten:", p.split("/")[-2], p.split("/")[-1])
