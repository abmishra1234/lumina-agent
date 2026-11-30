import io
import os
import sys
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

os.environ.setdefault("DATA_DIR", "/tmp/lumina-pytest")
os.environ["ANTHROPIC_API_KEY"] = ""   # tests never call external models
os.environ["GEMINI_API_KEY"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


@pytest.fixture(scope="session")
def client():
    from fastapi.testclient import TestClient

    from app.main import app

    with TestClient(app) as c:
        yield c


@pytest.fixture
def dark_jpeg() -> bytes:
    rng = np.random.default_rng(3)
    img = np.clip(rng.normal(50, 16, (360, 480, 3)), 0, 255).astype(np.uint8)
    buf = io.BytesIO()
    Image.fromarray(img).save(buf, "JPEG")
    return buf.getvalue()
