"""Установка SS observability в образ aso9864/langflow-v2.

Скрипт выполняется из Dockerfile после установки зависимостей:

    COPY components/observability/ /tmp/observability/
    RUN uv run python3 /tmp/observability/install_in_image.py

Действия:
1. ``uv pip install`` wheel ``ss_instrumentation`` 1.0.0;
2. копирует ``ss_observability.py`` в site-packages (рядом с ``langflow``);
3. патчит ``langflow/main.py``: импорт + ``setup_ss_observability(app)``
   в конце ``create_app()`` (перед ``return app``).

Идемпотентен: повторный запуск не дублирует изменения.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

OBSERVABILITY_MODULE_NAME = "ss_observability"
MARKER_COMMENT = (
    "# SS observability (TSLG/TSAU/TSTR/TSAM) — patch by install_in_image.py"
)


def find_site_packages() -> Path:
    """Находит site-packages текущего (uv) окружения."""
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            "import sysconfig; print(sysconfig.get_paths()['purelib'])",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    site_packages = Path(result.stdout.strip())
    if not (site_packages / "langflow").is_dir():
        msg = (
            f"Каталог langflow не найден в {site_packages} — "
            "скрипт должен идти после установки зависимостей"
        )
        raise RuntimeError(msg)
    return site_packages


def install_wheel(source_dir: Path) -> None:
    """Ставит wheel ss_instrumentation в текущее venv."""
    wheel = source_dir / "ss_instrumentation-1.0.0-py3-none-any.whl"
    if not wheel.exists():
        msg = f"Wheel не найден: {wheel}"
        raise RuntimeError(msg)

    uv = shutil.which("uv")
    if uv:
        subprocess.run([uv, "pip", "install", str(wheel)], check=True)
    else:
        subprocess.run([sys.executable, "-m", "pip", "install", str(wheel)], check=True)
    print(f"Установлен wheel: {wheel.name}")


def copy_module(source_dir: Path, site_packages: Path) -> None:
    """Копирует ss_observability.py в site-packages."""
    src = source_dir / f"{OBSERVABILITY_MODULE_NAME}.py"
    dst = site_packages / f"{OBSERVABILITY_MODULE_NAME}.py"
    shutil.copyfile(src, dst)
    print(f"Скопирован {OBSERVABILITY_MODULE_NAME}.py -> {dst}")


IMPORT_LINE = f"import {OBSERVABILITY_MODULE_NAME}"
CALL_LINE = f"    {OBSERVABILITY_MODULE_NAME}.setup_ss_observability(app)"
CALL_MARKER = (
    "    # SS observability (TSLG/TSAU/TSTR/TSAM): метрики /actuator/* и аудит TSAU"
)


def patch_main(site_packages: Path) -> None:
    """Добавляет импорт и вызов setup_ss_observability в langflow/main.py."""
    main_py = site_packages / "langflow" / "main.py"
    text = main_py.read_text(encoding="utf-8")

    if OBSERVABILITY_MODULE_NAME in text:
        print("langflow/main.py уже содержит observability-патч — пропускаю.")
        return

    lines = text.splitlines(keepends=True)

    anchor: int | None = None
    for idx, line in enumerate(lines):
        if line.lstrip().startswith("from fastapi import"):
            anchor = idx
            break
    if anchor is None:
        for idx, line in enumerate(lines):
            if line.lstrip().startswith("import ") or line.lstrip().startswith("from "):
                anchor = idx
                break
    if anchor is None:
        msg = "Не нашёл блок импортов в langflow/main.py"
        raise RuntimeError(msg)
    lines.insert(anchor + 1, f"{IMPORT_LINE}\n")

    # В конец create_app(): перед последним "    return app"
    return_idxs = [
        idx for idx, line in enumerate(lines) if line.strip() == "return app"
    ]
    if not return_idxs:
        msg = "Не нашёл 'return app' в langflow/main.py"
        raise RuntimeError(msg)
    insert_idx = return_idxs[-1]
    lines.insert(insert_idx, f"{CALL_MARKER}\n")
    lines.insert(insert_idx + 1, f"{CALL_LINE}\n")

    main_py.write_text("".join(lines), encoding="utf-8")
    print(f"Запатчен {main_py}: {IMPORT_LINE} + {CALL_LINE.strip()}")


def main() -> None:
    source_dir = Path(__file__).resolve().parent
    site_packages = find_site_packages()
    install_wheel(source_dir)
    copy_module(source_dir, site_packages)
    patch_main(site_packages)
    print("SS observability установлена.")


if __name__ == "__main__":
    main()
