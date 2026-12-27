import re
import sys

EDITS = [
    ("/home/sorokin/crawler/langflow-v2-114/custom_components/uploaded_file_component.py",
     'name="file_path"', 'input_types=["Str", "Message", "Data", "Text"]'),
    ("/home/sorokin/crawler/langflow-v2-114/custom_components/docling_remote_component.py",
     'name="input_files"', 'input_types=["File", "Data", "Message", "Str"]'),
    ("/home/sorokin/crawler/langflow-v2/custom_components/uploaded_file_component.py",
     'name="file_path"', 'input_types=["Str", "Message", "Data", "Text"]'),
    ("/home/sorokin/crawler/langflow-v2/custom_components/docling_remote_component.py",
     'name="input_files"', 'input_types=["File", "Data", "Message", "Str"]'),
]

for path, anchor, add in EDITS:
    src = open(path).read()
    if add in src:
        print("already:", path)
        continue
    # find the Input(...) block containing anchor and insert input_types before its closing )
    i = src.index(anchor)
    # find end of this call: matching close paren after anchor
    depth = 0
    j = src.rindex("(", 0, i)
    k = j
    while True:
        if src[k] == "(":
            depth += 1
        elif src[k] == ")":
            depth -= 1
            if depth == 0:
                break
        k += 1
    head = src[:k]
    if head.rstrip().endswith(",") or head.rstrip().endswith("("):
        src2 = head + f" {add}" + src[k:]
    else:
        src2 = head + f", {add}" + src[k:]
    compile(src2, path, "exec")
    open(path, "w").write(src2)
    print("patched:", path)
