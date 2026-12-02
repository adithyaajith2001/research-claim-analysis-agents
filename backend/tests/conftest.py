"""
Offline tests: no Gemini key, no network. Run from the backend folder:

    python -m pytest tests -q
"""
import os
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent

# Fake key so the agents take their "live" code paths; every Gemini call in
# these tests goes to a fake client, never to the network.
os.environ.setdefault("GEMINI_API_KEY", "test-key-not-real")
os.environ["LLM_CACHE"] = "off"

for path in (BACKEND / "retrievers", BACKEND):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
