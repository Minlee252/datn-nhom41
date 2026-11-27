"""ĐỢT "CHỈ GIÁM SÁT" (nhóm 41, v2.3) – số liệu cho câu hỏi 1 (khối giám sát), KHÔNG gọi NIKA agent/LLM.

Mỗi ca: dựng lab → chờ lab khỏe (đọc thụ động tới khi khớp hồ sơ, ghi số điểm lệch nền) → inject lỗi NIKA
(ca healthy: không inject) → theo_doi_day_du (chủ động + thụ động, tới khi cả hai cảnh báo hoặc hết vòng)
→ ghi canh_bao.jsonl + 1 dòng CSV → đóng lab. Không tốn tiền API.

Chạy (trong ~/nika, đã source .venv/bin/activate, DATN_HO_SO trỏ hồ sơ cỡ m):
    python -u ~/datn-nhom41/dieuphoi/chay_giam_sat.py --ca ~/datn-nhom41/thucnghiem/ca_m.csv --lan 1 --ten gs_m
Ca đã có trong CSV (cùng ca_id, lan) thì bỏ qua → chạy lại được khi bị ngắt.
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent / "mcp"))
OUT_DIR = Path(os.path.expanduser("~/datn-nhom41/ketqua/giamsat"))

COT = ["ca_id", "problem", "set", "size", "lan", "session", "inject_ok", "t_lab_khoe_s", "lech_nen",
       "phat_hien", "t_phat_hien_s", "chu_dong", "t_chu_dong_s", "thu_dong", "t_thu_dong_s", "so_vong",
       "trieu_chung_chu_dong", "trieu_chung_thu_dong", "t_tong_s", "ghi_chu"]


def tom_tat(ds: list[dict], toi_da: int = 4) -> str:
    def mot(x):
        if x.get("nguon") == "thu_dong":
            return f"{x['check']}@{x['node']}:{x['chi_tiet']}"
        return f"{x['check']}:{x.get('src')}->{x.get('dst') or ''}"
    s = "; ".join(mot(x) for x in ds[:toi_da])
    return s + (f"; …(+{len(ds) - toi_da})" if len(ds) > toi_da else "")


def mot_ca(ca: dict, lan: int, ten: str) -> dict:
    from vong_tu_dong import nika

    t0 = time.time()
    dong = {**{k: ca.get(k, "") for k in ("ca_id", "problem", "set", "size")}, "lan": lan}
    log = OUT_DIR / ten / f"{ca['ca_id']}_{lan}.log"
    overrides = dict(kv.split("=", 1) for kv in (ca.get("set") or "").split(";") if "=" in kv)

    rc, out, _ = nika("env", "run", "dc_clos", "-s", ca.get("size") or "s", log=log)
    m = re.search(r"session_id=(\S+)", out)
    if rc or not m:
        return {**dong, "ghi_chu": "dung lab loi", "t_tong_s": round(time.time() - t0, 1)}
    sid = m.group(1)
    dong["session"] = sid
    os.environ["NIKA_SESSION_ID"] = sid
    try:
        import apply_server as A
        from giam_sat_thu_dong import kiem_tra_thu_dong, theo_doi_day_du

        ho_so = A._ho_so()
        # 0) chờ lab khỏe (BGP hội tụ) – tối đa 120 s; ghi số điểm lệch còn lại để biết nền có sạch không
        t1, lech = time.time(), []
        while time.time() - t1 < 120:
            lech = kiem_tra_thu_dong(A._sh, ho_so)
            if not lech:
                break
            time.sleep(5)
        dong["t_lab_khoe_s"] = round(time.time() - t1, 1)
        dong["lech_nen"] = len(lech)
        if lech:
            dong["ghi_chu"] = ("nen lech: " + tom_tat(lech))[:200]

        # 1) inject
        if ca["problem"] != "healthy":
            # truyền session rõ ràng: nếu có >1 lab đang chạy, NIKA từ chối inject khi không có --session_id
            args = ["failure", "inject", ca["problem"], "--session_id", sid]
            for k, v in overrides.items():
                args += ["--set", f"{k}={v}"]
            rc, out, _ = nika(*args, log=log)
            dong["inject_ok"] = rc == 0 and "failure_inject_complete" in out
            if not dong["inject_ok"]:
                dong["ghi_chu"] = "inject NIKA that bai"
                return dong
        else:
            dong["inject_ok"] = True

        # 2) giám sát đầy đủ
        gs = theo_doi_day_du(A._sh, ho_so, chu_ky=3, so_vong=8, session=sid,
                             file_canh_bao=OUT_DIR / ten / sid / "canh_bao.jsonl", dung_khi="ca_hai")
        dong.update({k: gs[k] for k in ("phat_hien", "t_phat_hien_s", "chu_dong", "t_chu_dong_s",
                                        "thu_dong", "t_thu_dong_s")})
        dong["so_vong"] = len(gs["vong"])
        cb = {c["nguon"]: c for c in gs["canh_bao"]}
        dong["trieu_chung_chu_dong"] = tom_tat(cb["chu_dong"]["trieu_chung"]) if "chu_dong" in cb else ""
        dong["trieu_chung_thu_dong"] = tom_tat(cb["thu_dong"]["trieu_chung"]) if "thu_dong" in cb else ""
        (OUT_DIR / ten / sid).mkdir(parents=True, exist_ok=True)
        (OUT_DIR / ten / sid / "vong.json").write_text(json.dumps(gs["vong"], ensure_ascii=False, indent=1))
    finally:
        nika("session", "close", "--session_id", sid, "-y", log=log)
        dong["t_tong_s"] = round(time.time() - t0, 1)
    return dong


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ca", required=True, type=Path)
    ap.add_argument("--lan", type=int, default=1)
    ap.add_argument("--ten", required=True)
    a = ap.parse_args()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # chỉ cho 1 bộ chạy tại một thời điểm (27/11: lỡ chạy 2 bản song song → NIKA từ chối inject)
    import fcntl

    khoa = open(OUT_DIR / ".chay_giam_sat.lock", "w")
    try:
        fcntl.flock(khoa, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit("Đã có một bộ chạy giám sát khác đang chạy – dừng.")
    out_csv = OUT_DIR / f"{a.ten}.csv"
    xong = set()
    if out_csv.exists():
        with open(out_csv, encoding="utf-8") as f:
            xong = {(r["ca_id"], r["lan"]) for r in csv.DictReader(f)}
    with open(a.ca, encoding="utf-8") as f:
        ds = [r for r in csv.DictReader(f) if r.get("ca_id") and not r["ca_id"].startswith("#")]
    for i, ca in enumerate(ds, 1):
        if (ca["ca_id"], str(a.lan)) in xong:
            print(f"[{i}/{len(ds)}] {ca['ca_id']} đã có – bỏ qua")
            continue
        print(f"\n[{i}/{len(ds)}] ===== {ca['ca_id']} ({ca['problem']} {ca.get('set')}) lần={a.lan}", flush=True)
        try:
            dong = mot_ca(ca, a.lan, a.ten)
        except Exception as exc:  # noqa: BLE001
            import traceback

            traceback.print_exc()
            dong = {**{k: ca.get(k, "") for k in ("ca_id", "problem", "set", "size")}, "lan": a.lan,
                    "ghi_chu": f"LOI bo chay: {type(exc).__name__}: {str(exc)[:150]}"}
        moi = not out_csv.exists()
        with open(out_csv, "a", newline="", encoding="utf-8") as f:
            w = csv.DictWriter(f, fieldnames=COT, extrasaction="ignore")
            if moi:
                w.writeheader()
            w.writerow(dong)
        print(f"[{i}/{len(ds)}] → " + json.dumps({k: dong.get(k) for k in (
            "inject_ok", "lech_nen", "chu_dong", "t_chu_dong_s", "thu_dong", "t_thu_dong_s",
            "trieu_chung_thu_dong", "ghi_chu")}, ensure_ascii=False), flush=True)
    print(f"\nĐã ghi {out_csv}")


if __name__ == "__main__":
    main()
