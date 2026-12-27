#!/usr/bin/env python3
"""Расширяет types у Output(...) во всех кастомных компонентах для совместимости рёбер 1.14."""
import re
import sys

WIDE_TEXT = ["Message", "Data", "Str", "Text", "JSON"]
MAP = {
    "Message": WIDE_TEXT,
    "Data": ["Data", "JSON", "Message", "Str", "Text"],
    "JSON": ["JSON", "Data", "Message", "Str", "Text"],
    "dict": ["Data", "JSON", "Message", "Str", "Text"],
    "list": ["Data", "JSON", "Message", "Str", "Text"],
    "str": ["Str", "Message", "Data", "Text", "JSON"],
}


def widen_line(ln: str) -> str:
    if "Output(" not in ln:
        return ln
    m = re.search(r'types=\[([^\]]*)\]', ln)
    if m:
        cur = [x.strip().strip("'\"") for x in m.group(1).split(",") if x.strip()]
        new = set()
        for t in cur:
            new |= set(MAP.get(t, [t]))
        if not new:
            new = set(WIDE_TEXT)
        lit = "[" + ", ".join(f'"{x}"' for x in sorted(new)) + "]"
        return re.sub(r"types=\[[^\]]*\]", "types=" + lit, ln)
    m2 = re.search(r'name="(\w+)"', ln)
    if m2 and ln.rstrip().endswith("),"):
        lit = "[" + ", ".join(f'"{x}"' for x in WIDE_TEXT) + "]"
        return ln.rstrip()[:-2] + f", types={lit}),\n"
    return ln


for path in sys.argv[1:]:
    src = open(path).read()
    out = "".join(widen_line(ln) for ln in src.splitlines(keepends=True))
    if out != src:
        compile(out, path, "exec")
        open(path, "w").write(out)
        print("widened:", path.split("/")[-1])
