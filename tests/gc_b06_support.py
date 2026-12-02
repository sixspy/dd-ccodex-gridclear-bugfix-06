"""gridclear-bugfix-06 共享夹具：败方既留痕又落跑次。

本模块只放夹具与断言辅助，不含用例（用例见 gc_b06_loser_run.py /
gc_b06_mirage_loser.py / gc_b06_race_loser.py）。

约定：
- 正式出清跑次锁键 = ``run:<period_id>``，由锁争用服务统一裁定。
- 争用败方只允许写审计痕（action=争用失败），不得写 clearing_runs。
"""
from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from typing import Callable

import pytest
from fastapi.testclient import TestClient

import db
from app import app

RUN_LOCK_PREFIX = "run"


def run_lock_key(period_id: int) -> str:
    """正式出清跑次锁键（与后端 locks_svc 保持一致）。"""
    return f"{RUN_LOCK_PREFIX}:{period_id}"


@pytest.fixture()
def b06_db(tmp_path, monkeypatch):
    """每个用例独立库，避免跑次/痕互相污染。"""
    monkeypatch.setattr("db.DB_PATH", tmp_path / "b06.db")
    db.init_db()
    yield


def new_client() -> TestClient:
    return TestClient(app)


def login_headers(client: TestClient, user: str = "dispatcher", password: str = "grid123") -> dict:
    token = client.post(
        "/api/login", json={"username": user, "password": password}
    ).json()["token"]
    return {"Authorization": "Bearer " + token}


def add_dispatcher(username: str, password: str = "grid123") -> None:
    """补一个调度席，用于制造双路争用（种子只有单个 dispatcher）。"""
    with db.connect() as conn:
        conn.execute(
            """INSERT OR IGNORE INTO users(username,password_sha,role,display_name)
               VALUES (?,?,?,?)""",
            (username, db.sha_password(password), "dispatcher", username),
        )
        conn.commit()


def first_period(client: TestClient) -> int:
    periods = client.get("/api/market/periods", headers=login_headers(client)).json()["items"]
    return periods[0]["id"]


def close_gate(client: TestClient, headers: dict, period_id: int) -> None:
    resp = client.post(f"/api/gates/{period_id}/close", headers=headers)
    assert resp.status_code == 200, resp.text


def formal_runs(period_id: int) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT * FROM clearing_runs
               WHERE period_id=? AND run_mode='formal'
               ORDER BY id""",
            (period_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def trial_runs(period_id: int) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(
            """SELECT * FROM clearing_runs
               WHERE period_id=? AND run_mode='trial'
               ORDER BY id""",
            (period_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def snapshots_for(period_id: int) -> list[dict]:
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT * FROM clearing_snapshots WHERE period_id=? ORDER BY id",
            (period_id,),
        ).fetchall()
    return [dict(r) for r in rows]


def contention_traces(actor: str | None = None, target: str | None = None) -> list[dict]:
    clauses = ["action='争用失败'"]
    params: list = []
    if actor:
        clauses.append("actor=?")
        params.append(actor)
    if target:
        clauses.append("target=?")
        params.append(target)
    with db.connect() as conn:
        rows = conn.execute(
            f"SELECT * FROM audit_logs WHERE {' AND '.join(clauses)} ORDER BY id",
            params,
        ).fetchall()
    return [dict(r) for r in rows]


def lock_holder(lock_key: str) -> str | None:
    with db.connect() as conn:
        row = conn.execute(
            "SELECT holder FROM row_locks WHERE lock_key=?", (lock_key,)
        ).fetchone()
    return row["holder"] if row else None


def dual_race(calls: list[Callable[[], object]]) -> list:
    """双路同时起跑：线程齐到栅栏后一并压入争用写口。"""
    barrier = threading.Barrier(len(calls))

    def _hit(fn: Callable[[], object]):
        barrier.wait()
        return fn()

    with ThreadPoolExecutor(max_workers=len(calls)) as pool:
        futures = [pool.submit(_hit, fn) for fn in calls]
        return [f.result() for f in futures]
