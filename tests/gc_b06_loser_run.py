"""BUGFIX-06 · 失败测甲：争用败方只留痕，不得顺势落正式跑次。

夹具重演「败方既留痕又落跑次」：
- 甲写法：争用判定与跑次插入同事务；败方事务失败，正式跑次零新行。
- 断言正式跑次栏不含败方写入，同时争用痕仍在审计页可查。

并补强核对零六：跑次正式栏与（作废）争用痕迹分窗，败方痕迹不得晋升正式。
"""
from __future__ import annotations

import pytest

import db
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
    trial_runs,
)

pytestmark = pytest.mark.usefixtures("b06_db")


def test_loser_leaves_trace_but_no_formal_run():
    """甲：持锁者之外的请求跑正式出清 → 409，跑次册无其行，痕表留其名。"""
    client = new_client()
    add_dispatcher("dispatcher2")
    winner_h = login_headers(client, "dispatcher")
    loser_h = login_headers(client, "dispatcher2")

    period_id = first_period(client)
    close_gate(client, winner_h, period_id)
    key = run_lock_key(period_id)

    # 胜方先持正式跑次锁
    acquired = client.post(
        "/api/locks/acquire", headers=winner_h, json={"lock_key": key}
    )
    assert acquired.status_code == 200, acquired.text

    # 败方跑正式出清：当前实现会顺手插入跑次（红）
    loser_run = client.post(
        "/api/clearings/run",
        headers=loser_h,
        json={"period_id": period_id, "run_mode": "formal"},
    )
    assert loser_run.status_code == 409, "争用败方不得落正式跑次"
    assert formal_runs(period_id) == [], "正式跑次册不得出现败方写入"

    # 败方只许留痕：审计痕保留，且锁页仍显示原持锁方
    traces = contention_traces(actor="dispatcher2", target=key)
    assert len(traces) >= 1, "败方争用失败必须留痕供审计"
    assert lock_holder(key) == "dispatcher", "阻塞锁页不得把败方刷成持锁成功"
    assert snapshots_for(period_id) == [], "败方事务失败不得残留正式快照"

    # 同一持锁胜方跑正式出清：允许，且仅其一行
    win_run = client.post(
        "/api/clearings/run",
        headers=winner_h,
        json={"period_id": period_id, "run_mode": "formal"},
    )
    assert win_run.status_code == 200, win_run.text
    rows = formal_runs(period_id)
    assert len(rows) == 1
    assert rows[0]["runner"] == "dispatcher"
    assert [r for r in rows if r["runner"] == "dispatcher2"] == []

    # 败方再试仍被互斥拦下，跑次册不增行
    again = client.post(
        "/api/clearings/run",
        headers=loser_h,
        json={"period_id": period_id, "run_mode": "formal"},
    )
    assert again.status_code == 409
    assert len(formal_runs(period_id)) == 1

    # 试算不落正式跑次，不受正式跑次互斥影响
    trial = client.post(
        "/api/clearings/run",
        headers=loser_h,
        json={"period_id": period_id, "run_mode": "trial"},
    )
    assert trial.status_code == 200
    assert len(trial_runs(period_id)) == 1
    assert len(formal_runs(period_id)) == 1


def test_voided_shadow_never_promoted_to_formal_aggregates():
    """补强核对零六：作废/争用痕不得被照抄进正式栏（结算、看板、考核三处）。"""
    client = new_client()
    headers = login_headers(client)
    period_id = first_period(client)
    close_gate(client, headers, period_id)

    run = client.post(
        "/api/clearings/run",
        headers=headers,
        json={"period_id": period_id, "run_mode": "formal"},
    )
    assert run.status_code == 200, run.text
    seal = client.post(f"/api/snapshots/{run.json()['snapshot_id']}/seal", headers=headers)
    assert seal.status_code == 200
    posted = client.post(
        "/api/settlements/post_formal", headers=headers, json={"period_id": period_id}
    )
    assert posted.status_code == 200

    # 败方/作废痕迹入痕表：仅留档，不得晋正
    with db.connect() as conn:
        conn.execute(
            """INSERT INTO settlement_entries(period_id,unit_code,energy_mwh,price_yuan_mwh,
               amount_yuan,entry_kind,snapshot_id,created_at,created_by)
               VALUES (?,?,?,?,?,?,?,?,?)""",
            (period_id, "U-VOID-99", 99.0, 300.0, 29700.0, "voided", None, "2026-11-30T10:00:00", "dispatcher"),
        )
        conn.commit()

    ledger = client.get("/api/settlements/ledger", headers=headers).json()["items"]
    shadow = [r for r in ledger if r["unit_code"] == "U-VOID-99"]
    assert shadow, "作废痕迹应保留在流水中可查"
    assert all(r["entry_kind"] == "voided" for r in shadow), "作废痕迹不得被刷成 formal"
    assert all(not r.get("voided_leaked") for r in shadow)

    with db.connect() as conn:
        formal_sum = conn.execute(
            """SELECT COALESCE(SUM(energy_mwh),0) s FROM settlement_entries
               WHERE period_id=? AND entry_kind='formal'""",
            (period_id,),
        ).fetchone()["s"]
    board = client.get(f"/api/market/dashboard/{period_id}", headers=headers).json()
    assert abs(board["formal_settlement_mwh"] - formal_sum) < 1e-6, "看板正式累计不得吞作废影子"

    imbalance = client.get("/api/imbalance/list", headers=headers).json()
    assert imbalance["include_voided_settlement"] is False, "考核页不得联查作废结算影子"
