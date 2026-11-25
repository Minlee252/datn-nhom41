"""KHỐI GIÁM SÁT (nhóm 41): đo SLO định kỳ theo hồ sơ mạng; phát hiện vi phạm → kích hoạt xử lý.

Dùng chung probe với kiểm tra sau (kiem_tra_sau.do_mot_lan): ping 2 chiều client↔server, DNS, HTTP, phiên BGP.
Cảnh báo khi một vòng đo có phép đo không đạt VÀ vòng kế tiếp vẫn không đạt (2 vòng liên tiếp)
để tránh báo động giả do dao động.

Chạy độc lập (demo):
    NIKA_SESSION_ID=$SID python ~/datn-nhom41/mcp/giam_sat.py --tu-dong     # phát hiện → chẩn đoán → xử lý
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))


def theo_doi(sh, ho_so: dict, chu_ky: float = 5.0, so_vong: int = 6) -> dict:
    """Đo tối đa so_vong vòng; trả khi có 2 vòng liên tiếp không đạt (phát hiện) hoặc hết vòng."""
    from kiem_tra_sau import do_mot_lan

    t0, lien_tiep, vong = time.time(), 0, []
    for k in range(1, so_vong + 1):
        kq = do_mot_lan(sh, ho_so)
        loi = [x for x in kq if not x["ok"]]
        vong.append({"vong": k, "t_s": round(time.time() - t0, 1), "khong_dat": len(loi)})
        lien_tiep = lien_tiep + 1 if loi else 0
        if lien_tiep >= 2:
            return {"phat_hien": True, "t_phat_hien_s": round(time.time() - t0, 1), "vong": vong,
                    "trieu_chung": loi}
        time.sleep(chu_ky)
    return {"phat_hien": False, "t_phat_hien_s": None, "vong": vong, "trieu_chung": []}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--tu-dong", action="store_true", help="phát hiện thì tự chẩn đoán + xử lý")
    ap.add_argument("--so-vong", type=int, default=60)
    a = ap.parse_args()
    import apply_server as A

    kq = theo_doi(A._sh, A._ho_so(), so_vong=a.so_vong)
    print(json.dumps({k: v for k, v in kq.items() if k != "trieu_chung"}, ensure_ascii=False))
    for x in kq["trieu_chung"]:
        print("  triệu chứng:", x)
    if kq["phat_hien"] and a.tu_dong:
        sys.path.insert(0, str(Path(__file__).parent.parent / "dieuphoi"))
        from vong_tu_dong import chan_doan, xu_ly

        sid = os.environ["NIKA_SESSION_ID"]
        print("[giam_sat] → kích hoạt chẩn đoán NIKA:", chan_doan(sid))
        xu_ly(sid)
