"""出清演算：正式须已关闸；试算不写正式快照。

BUGFIX-06：正式出清须在跑次锁内完成「争用判定 + 跑次插入」同一事务；
争用败方仅留审计痕，不得落正式跑次、不得残留正式快照。
"""
from __future__ import annotations

import json
import sqlite3

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from auth import AuthHeader, require_dispatcher
from clearing_engine import merit_order_clear, replay_clearing_audit, validate_segment_curve
from db import connect, gate_is_closed, now_iso, write_audit
from locks_svc import record_contention_loss, run_lock_key, try_claim_lock

router = APIRouter(tags=["clearing"])


class RunClearingIn(BaseModel):
    period_id: int
    run_mode: str = Field(pattern="^(formal|trial)$")
    price_cap: float = 1500.0


@router.get("/api/clearings/runs")
def list_runs(authorization: AuthHeader):
    from auth import require_user

    require_user(authorization)
    with connect() as conn:
        rows = conn.execute(
            """SELECT cr.*, dp.period_code, md.trade_date
               FROM clearing_runs cr
               JOIN delivery_periods dp ON dp.id=cr.period_id
               JOIN market_days md ON md.id=dp.market_day_id
               ORDER BY cr.id DESC LIMIT 100"""
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/api/clearings/run")
def run_clearing(body: RunClearingIn, authorization: AuthHeader):
    user = require_dispatcher(authorization)
    return _run_clearing_tx(body, user)


def _run_clearing_tx(body: RunClearingIn, user: str):
    """甲写法：争用判定与跑次插入同一事务。败方只留痕，正式跑次零新行。"""
    claim_key = run_lock_key(body.period_id) if body.run_mode == "formal" else None
    with connect() as conn:
        if claim_key:
            ok, holder = try_claim_lock(conn, claim_key, user)
            if not ok:
                # 争用败方：事务整笔回滚（不落跑次/快照），仅独立提交审计痕。
                conn.rollback()
                record_contention_loss(user, claim_key, holder)
                raise HTTPException(409, "跑次锁被占用，争用败方不落正式跑次")
        per = conn.execute(
            "SELECT id, demand_mwh FROM delivery_periods WHERE id=?",
            (body.period_id,),
        ).fetchone()
        if not per:
            raise HTTPException(404, "交割时段不存在")

        if body.run_mode == "formal" and not gate_is_closed(conn, body.period_id):
            raise HTTPException(409, "申报闸未关，禁止正式出清")

        segments = conn.execute(
            """SELECT unit_code, segment_no, price_yuan_mwh, quantity_mwh
               FROM bid_segments WHERE period_id=? AND bid_status='submitted'""",
            (body.period_id,),
        ).fetchall()
        seg_list = [dict(s) for s in segments]
        issues = validate_segment_curve(seg_list)
        if issues:
            raise HTTPException(400, "报价段校验失败: " + "; ".join(issues[:3]))

        demand_slices = [
            {
                "participant_key": "grid_demand",
                "demand_mwh": float(per["demand_mwh"]),
                "max_price_yuan_mwh": body.price_cap,
            }
        ]
        outcome = merit_order_clear(seg_list, demand_slices, price_cap=body.price_cap)
        audit_pack = replay_clearing_audit(outcome)
        payload = {
            "outcome": audit_pack,
            "slices": [
                {
                    "unit_code": s.unit_code,
                    "segment_no": s.segment_no,
                    "cleared_mwh": s.cleared_mwh,
                    "offer_price": s.offer_price,
                }
                for s in outcome.slices
            ],
            "supply_stack": list(outcome.supply_stack),
        }

        try:
            cur = conn.execute(
                """INSERT INTO clearing_runs(period_id,run_mode,marginal_price,total_cleared_mwh,
                   runner,created_at,payload_json)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    body.period_id,
                    body.run_mode,
                    outcome.marginal_price,
                    outcome.total_cleared_mwh,
                    user,
                    now_iso(),
                    json.dumps(payload, ensure_ascii=False),
                ),
            )
        except sqlite3.IntegrityError:
            # 唯一索引兜底：同段正式跑次已存在，整笔回滚，痕迹按争用败方留审计。
            conn.rollback()
            record_contention_loss(user, claim_key, None)
            raise HTTPException(409, "该时段正式跑次已存在，禁止重复落册")
        run_id = cur.lastrowid

        snapshot_status = "trial" if body.run_mode == "trial" else "pending_seal"
        snap_cur = conn.execute(
            """INSERT INTO clearing_snapshots(run_id,period_id,snapshot_status,marginal_price,
               total_cleared_mwh,detail_json,created_at)
               VALUES (?,?,?,?,?,?,?)""",
            (
                run_id,
                body.period_id,
                snapshot_status,
                outcome.marginal_price,
                outcome.total_cleared_mwh,
                json.dumps(payload, ensure_ascii=False),
                now_iso(),
            ),
        )
        snapshot_id = snap_cur.lastrowid
        write_audit(
            conn,
            user,
            "跑出清",
            f"period:{body.period_id}",
            {"mode": body.run_mode, "run_id": run_id, "snapshot_id": snapshot_id},
        )
        if claim_key:
            # 跑次锁随正式跑次同事务释放：不留长期占位，也不给败方可乘之机。
            conn.execute("DELETE FROM row_locks WHERE lock_key=?", (claim_key,))
            write_audit(conn, user, "释放锁", claim_key, {"auto": "formal_run"})
        conn.commit()

    return {
        "run_id": run_id,
        "snapshot_id": snapshot_id,
        "run_mode": body.run_mode,
        "marginal_price_yuan_mwh": outcome.marginal_price,
        "total_cleared_mwh": outcome.total_cleared_mwh,
        "persisted_formal_snapshot": body.run_mode == "formal",
        "audit": audit_pack,
    }