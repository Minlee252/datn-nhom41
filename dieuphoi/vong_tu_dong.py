"""Các bước của vòng tự động, dùng chung cho giám sát (demo) và bộ chạy thực nghiệm."""

from __future__ import annotations

import asyncio
import os
import subprocess
import time
from pathlib import Path

NIKA_DIR = Path(os.path.expanduser(os.getenv("DATN_NIKA_DIR", "~/nika")))


def nika(*args: str, log: Path | None = None, timeout: int = 1800) -> tuple[int, str, float]:
    """Chạy lệnh nika (trong ~/nika), trả (mã thoát, output, giây)."""
    t0 = time.time()
    p = subprocess.run(["nika", *args], cwd=NIKA_DIR, capture_output=True, text=True, timeout=timeout)
    out = (p.stdout or "") + (p.stderr or "")
    if log:
        log.parent.mkdir(parents=True, exist_ok=True)
        with open(log, "a", encoding="utf-8") as f:
            f.write(f"\n$ nika {' '.join(args)}\n{out}")
    return p.returncode, out, round(time.time() - t0, 1)


def chan_doan(session_id: str, log: Path | None = None) -> dict:
    """NIKA chẩn đoán + nộp ở session mode (lab không bị đóng)."""
    rc, out, t = nika("agent", "run", "--session_id", session_id, log=log)
    return {"rc": rc, "t_chan_doan_s": t, "ok": rc == 0 and "SUBMISSION] completed" in out}


def xu_ly(session_id: str) -> dict:
    """Bộ điều phối của nhóm (đề xuất → kiểm soát → áp dụng → kiểm tra sau)."""
    import sys

    sys.path.insert(0, str(Path(__file__).parent))
    from de_xuat import chay

    return asyncio.run(chay(session_id))
