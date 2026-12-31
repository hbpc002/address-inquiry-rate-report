"""合约到期提醒独立定时进程。

Docker 中与 API 进程并行启动；数据库 advisory lock 与投递唯一键保证多实例下不会重复。
"""
from __future__ import annotations

import time
import traceback

from app.models.database import SessionLocal
from app.services.contract_reminders import run_due_reminders, worker_should_run


def run_once() -> bool:
    db = SessionLocal()
    try:
        should_run, _setting, _now = worker_should_run(db)
        if should_run:
            result = run_due_reminders(db, trigger="schedule")
            print(f"[contract-reminder-worker] run result: {result}", flush=True)
        return True
    except Exception:
        print(f"[contract-reminder-worker] error: {traceback.format_exc()}", flush=True)
        return False
    finally:
        db.close()


def main() -> None:
    print("[contract-reminder-worker] started", flush=True)
    while True:
        ok = run_once()
        time.sleep(30 if ok else 5)


if __name__ == "__main__":
    main()
