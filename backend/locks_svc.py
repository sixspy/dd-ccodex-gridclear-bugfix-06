"""行级争用锁与变更留痕（出清台编辑互斥）。

BUGFIX-06：争用败方只许留痕，禁止顺手落正式跑次。
正式出清采用「甲」写法——争用判定与跑次插入同事务；败方事务失败，
正式跑次不新增行，败方痕迹单独提交进审计页（影子表一律不建，避免混写）。
"""
from __future__ import annotations

import sqlite3

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from auth import AuthHeader, require_dispatcher, require_user
from db import connect, now_iso, write_audit

router = APIRouter(tags=["locks"])

RUN_LOCK_PREFIX = "run"


def run_lock_key(period_id: int) -> str:
    """正式出清跑次锁键；与前端/测试口径一致。"""
    return f"{RUN_LOCK_PREFIX}:{period_id}"


def try_claim_lock(
    conn: sqlite3.Connection,
    lock_key: str,
    holder: str,
    ttl_seconds: int = 300,
) -> tuple[bool, str | None]:
    """在调用方事务内原子抢占锁；返回 (是否得锁, 当前持锁人)。

    条件 UPSERT 只有持锁人相同才更新（rowcount=1），否则零行；
    不提交、不回滚，由调用方决定整笔事务成败。
    """
    cur = conn.execute(
        """INSERT INTO row_locks(lock_key,holder,acquired_at,ttl_seconds)
           VALUES (?,?,?,?)
           ON CONFLICT(lock_key) DO UPDATE SET holder=excluded.holder,
             acquired_at=excluded.acquired_at, ttl_seconds=excluded.ttl_seconds
           WHERE row_locks.holder=excluded.holder""",
        (lock_key, holder, now_iso(), ttl_seconds),
    )
    if cur.rowcount == 1:
        return True, holder
    busy = conn.execute(
        "SELECT holder FROM row_locks WHERE lock_key=?", (lock_key,)
    ).fetchone()
    return False, (busy["holder"] if busy else None)


def record_contention_loss(actor: str, lock_key: str, holder: str | None) -> None:
    """败方痕迹单独提交：只进审计页，绝不与跑次同库同窗。"""
    with connect() as conn:
        write_audit(conn, actor, "争用失败", lock_key, {"holder": holder})
        conn.commit()


class LockIn(BaseModel):
    lock_key: str
    ttl_seconds: int = 300


@router.get("/api/locks")
def list_locks(authorization: AuthHeader):
    require_user(authorization)
    with connect() as conn:
        rows = conn.execute(
            "SELECT lock_key,holder,acquired_at,ttl_seconds FROM row_locks ORDER BY acquired_at DESC"
        ).fetchall()
    return {"items": [dict(r) for r in rows]}


@router.post("/api/locks/acquire")
def acquire(body: LockIn, authorization: AuthHeader):
    user = require_dispatcher(authorization)
    with connect() as conn:
        ok, holder = try_claim_lock(conn, body.lock_key, user, body.ttl_seconds)
        if not ok:
            conn.rollback()
        else:
            write_audit(conn, user, "获取锁", body.lock_key, {})
            conn.commit()
    # 败方只留痕：独立事务提交审计，不污染锁表
    if not ok:
        record_contention_loss(user, body.lock_key, holder)
        raise HTTPException(409, "资源已被占用")
    return {"lock_key": body.lock_key, "holder": user}


@router.post("/api/locks/release")
def release(body: LockIn, authorization: AuthHeader):
    user = require_dispatcher(authorization)
    with connect() as conn:
        row = conn.execute(
            "SELECT holder FROM row_locks WHERE lock_key=?", (body.lock_key,)
        ).fetchone()
        if not row:
            return {"released": False}
        if row["holder"] != user:
            raise HTTPException(403, "非锁持有人不可释放")
        conn.execute("DELETE FROM row_locks WHERE lock_key=?", (body.lock_key,))
        write_audit(conn, user, "释放锁", body.lock_key, {})
        conn.commit()
    return {"released": True}