import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STARTER = ROOT / "starter"
for path in (ROOT, STARTER):
    text = str(path)
    if text not in sys.path:
        sys.path.insert(0, text)
