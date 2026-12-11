"""Delete tool caches and the local warehouse file (used by `make clean`)."""

from __future__ import annotations

import shutil

from text_to_sql.config import PROJECT_ROOT, WAREHOUSE_PATH

TARGETS = [PROJECT_ROOT / ".pytest_cache", PROJECT_ROOT / ".ruff_cache", WAREHOUSE_PATH.parent]


def main() -> None:
    for path in TARGETS:
        if path.exists():
            shutil.rmtree(path)
            print(f"removed {path.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
