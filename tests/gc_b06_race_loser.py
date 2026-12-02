"""BUGFIX-06 · 失败测丙：双路抢跑次锁，败方互斥——痕记双成，跑次册只一行。

用并发双请求脚本压败方写口：两路同时跑正式出清，只许一路落跑次。
"""
from __future__ import annotations

import pytest

import db
from gc_b06_support import (
    add_dispatcher,
    b06_db,
    close_gate,
    contention_traces,
    dual_race,
    first_period,
    formal_runs,
    login_headers,
    new_client,
    run_lock_key,
    snapshots_for,
)

pytestmark = pytest.mark.usefixtures("b06_db")


def test_dual_race_only_one_formal_run_and_trace_both():
    client = new_client()
    add_dispatcher("dispatcher2")
    period_id = first_period(client)
    winner_h = login_headers(client, "dispatcher")
    loser_h = login_headers(client, "dispatcher2")
    close_gate(client, winner_h, period_id)
    key = run_lock_key(period_id)

    def route(headers: dict):
        # TestClient 每路独立，避免共享连接串行
        return new_client().post(
            "/api/clearings/run",
            headers=headers,
            json={"period_id": period_id, "run_mode": "formal"},
        )

    inputs = [(winner_h, "dispatcher"), (loser_h, "dispatcher2")]
    results = dual_race([
        lambda: route(inputs[0][0]),
        lambda: route(inputs[1][0]),
    ])
    codes = sorted(r.status_code for r in results)
    assert codes == [200, 409], f"双路须一成一败，实际 {codes}"

    winner_headers = [h for (h, _), r in zip(inputs, results) if r.status_code == 200][0]
    loser_headers = [h for (h, _), r in zip(inputs, results) if r.status_code == 409][0]

    asserted_formal = formal_runs(period_id)
    assert len(asserted_formal) == 1, "双路争用后正式跑次只许一行"
    assert len(snapshots_for(period_id)) == 1

    # 败方留痕：痕表有争用失败记录，且该痕指向其自身
    traces = contention_traces(target=key)
    assert len(traces) >= 1
    loser_actor = traces[-1]["actor"]
    assert loser_actor != asserted_formal[0]["runner"]

    # 胜方行以 runner 命名，败方在任何跑次/快照中都不得出现
    with db.connect() as conn:
        loser_runs = conn.execute(
            """SELECT COUNT(*) c FROM clearing_runs
               WHERE period_id=? AND runner=?""",
            (period_id, loser_actor),
        ).fetchone()["c"]
        loser = conn.execute(
            """SELECT COUNT(*) c FROM settlement_entries WHERE created_by=?""",
            (loser_actor,),
        ).fetchone()["c"]
    assert loser_runs == 0, "败方不得落正式跑次"
    assert loser == 0
    # 且败方（真正被拒的一路）再压一次仍被互斥
    retry = route(loser_headers)
    assert retry.status_code == 409
    assert len(formal_runs(period_id)) == 1

    # 胜方再压一次：唯一正式跑次已存在，同样只拒不再落册
    dup = route(winner_headers)
    assert dup.status_code == 409
    assert len(formal_runs(period_id)) == 1
