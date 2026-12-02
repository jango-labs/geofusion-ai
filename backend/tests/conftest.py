import os, tempfile, pytest
from pathlib import Path
from fastapi.testclient import TestClient

@pytest.fixture(scope="session")
def client():
    from geofusion import db, config
    tmp = Path(tempfile.mkdtemp(prefix="gf_test_"))
    config.EXPORTS = tmp / "exports"; config.BACKUPS = tmp / "backups"; config.DB_PATH = tmp / "t.db"
    db.reset_for_tests(config.DB_PATH)
    from geofusion.app import app
    from geofusion import ollama as _o
    _o._cache.update(t=0.0, v=None)
    with TestClient(app, base_url="http://127.0.0.1:8850") as c:
        yield c
