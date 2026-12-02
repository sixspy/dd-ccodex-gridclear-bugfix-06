"""BUGFIX-06 · 失败测乙：阻塞锁页不得把争用败方刷成持锁成功。

夹具：败方被拒后，锁页（/api/locks）与阻塞锁页（/api/congestion/status）
都必须坚持原持锁方，且败方留痕仍可查。
"""
from __future__ import annotations

import pytest

from gc_b06_support import (
    add_dispatcher,
    b06_db,
    close_gate,
    contention_traces,
    first_period,
    formal_runs,
    lock_holder,
    login_headers,
    new_client,
    run_lock_key,
    snapshots_for,
)

pytestmark = pytest.mark.usefixtures("b06_db")


def test_lock_page_keeps_winner_holder():
    client = new_client()
    add_dispatcher("dispatcher2")
    winner_h = login_headers(client, "dispatcher")
    loser_h = login_headers(client, "dispatcher2")
    period_id = first_period(client)
    close_gate(client, winner_h, period_id)
    key = run_lock_key(period_id)

    assert client.post(
        "/api/locks/acquire", headers=winner_h, json={"lock_key": key}
    ).status_code == 200

    # 败方抢同一锁：拒，且锁页仍是胜方
    denied = client.post(
        "/api/locks/acquire", headers=loser_h, json={"lock_key": key}
    )
    assert denied.status_code == 409, "败方不得持锁成功"
    page = client.get("/api/locks", headers=winner_h).json()["items"]
    row = [r for r in page if r["lock_key"] == key]
    assert row and row[0]["holder"] == "dispatcher"
    assert lock_holder(key) == "dispatcher"
    # 败方痕入审计页
    assert client.get(
        "/api/audit/logs",
        headers=winner_h,
        params={"action": "争用失败", "actor": "dispatcher2"},
    ).json()["items"]

    # 阻塞锁页：败方跑正式出清被拒后，阻塞锁不得被其顺手刷成已锁定
    blocked_run = client.post(
        "/api/clearings/run",
        headers=loser_h,
        json={"period_id": period_id, "run_mode": "formal"},
    )
    assert blocked_run.status_code == 409
    cong = client.get("/api/congestion/status", headers=winner_h).json()["items"]
    cong_row = [r for r in cong if r["period_id"] == period_id][0]
    assert cong_row["locked"] == 0 and cong_row["locked_by"] is None
    assert lock_holder(key) == "dispatcher"
    assert formal_runs(period_id) == []
    assert snapshots_for(period_id) == []
    # 败方争用痕（跑次锁键）仍在
    assert contention_traces(actor="dispatcher2", target=key)
