import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT / "tests"))

import fake_qt  # noqa: E402

fake_qt.install()   # no-op quando o PySide6 real está instalado
