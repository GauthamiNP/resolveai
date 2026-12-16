import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp(prefix="resolveai-test-")
os.environ["RESOLVEAI_DATA_DIR"] = _tmp
os.environ["RESOLVEAI_LLM"] = "mock"
os.environ.setdefault("RESOLVEAI_POLICY_SEARCH", "keyword")  # fast; vector search has its own test
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402


@pytest.fixture(autouse=True)
def fresh_db():
    from resolveai.config import settings
    from resolveai.seed import seed
    settings.fault_rate = 0.0
    seed()
    yield
