# -*- coding: utf-8 -*-
"""pytest 共享夹具：每个测试独立临时库，避免污染与串卷。"""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

BACKEND = Path(__file__).resolve().parents[1]
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

仓库根 = Path(__file__).resolve().parents[2]


@pytest.fixture()
def 库环境(tmp_path, monkeypatch):
    monkeypatch.setenv("数据目录", str(tmp_path))
    monkeypatch.setenv("预置目录", str(仓库根 / "fixtures"))
    import app.db as dbmod

    dbmod.数据目录 = tmp_path
    dbmod.库路径 = tmp_path / "影卷.db"
    from app import seed

    seed.初始化库()
    return tmp_path


@pytest.fixture()
def client(库环境):
    from fastapi.testclient import TestClient

    from app.main import app

    return TestClient(app)


@pytest.fixture()
def c(库环境):
    from app.db import 连接

    conn = 连接()
    try:
        yield conn
    finally:
        conn.close()
