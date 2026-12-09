"""PIS CLI — 命令列入口

用法：
    python -m pis inject --type conversation --content "下週三見面"
"""

import sys
from pathlib import Path


# Ensure src/ is on the path so `pis` package is importable
_src = Path(__file__).resolve().parent.parent
if str(_src) not in sys.path:
    sys.path.insert(0, str(_src))

from pis.cli import main  # noqa: E402

if __name__ == "__main__":
    main()
