from __future__ import annotations

import os
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

os.environ["ENABLE_SCHEDULER_WORKER"] = "false"

from app.core.config import get_settings
from app.core.db import reset_store_for_tests
from app.main import create_app


@pytest.fixture()
def client(tmp_path: Path):
    db_file = tmp_path / "test_app.db"
    os.environ["SQLITE_PATH"] = str(db_file)
    get_settings.cache_clear()
    reset_store_for_tests(str(db_file))
    app = create_app()
    with TestClient(app) as tc:
        yield tc
