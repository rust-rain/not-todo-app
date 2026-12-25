from datetime import datetime

import pytest

from nottodo.service import TaskService
from nottodo.store import Store

NOW = datetime(2026, 12, 5, 9, 0, 0)


@pytest.fixture
def svc(tmp_path):
    return TaskService(Store(tmp_path / "t.db"), clock=lambda: NOW)
