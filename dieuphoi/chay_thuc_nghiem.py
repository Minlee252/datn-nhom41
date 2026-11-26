"""BỘ CHẠY THỰC NGHIỆM (nhóm 41). Mỗi ca: dựng lab → inject (kiểm tra thành công) → GIÁM SÁT
→ NIKA chẩn đoán → BỘ ĐIỀU PHỐI xử lý (on/off) → GIÁM KHẢO chấm (verify_fault + SLO) → đóng lab
→ điểm NIKA (nika eval metrics) → ghi 1 dòng CSV.

Danh sách ca: file CSV cột  ca_id,problem,set,size   (set dạng "k=v;k=v", problem=healthy = không inject)

Chạy (trong ~/nika, đã source .venv/bin/activate):
    python ~/datn-nhom41/dieuphoi/chay_thuc_nghiem.py --ca ~/datn-nhom41/thucnghiem/ca_s_thu.csv \
        --kiem-soat on --lan 1 --ten thu_s
Ca nào đã có trong CSV kết quả (cùng ca_id, kiem_soat, lan) thì bỏ qua → chạy lại được khi bị ngắt.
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
OUT_DIR = Path(os.path.expanduser("~/datn-nhom41/ketqua/thucnghiem"))

COT = ["ca_id", "problem", "set", "size", "kiem_soat", "planner", "lan", "session", "inject_ok",
       "giam_sat_phat_hien", "t_phat_hien_s",
       "nika_detection", "nika_localization_f1", "nika_rca_f1", "nika_fault_type_f1", "nika_steps",
       "nika_in_tokens", "nika_out_tokens", "t_chan_doan_s",
       "trang_thai", "so_lan_de_xuat", "so_buoc_bi_chan", "so_rollback", "slo_truoc_ok", "slo_sau_ok",
       "verify_cham_duoc", "verify_loi_con", "t_xu_ly_s", "token_de_xuat", "t_tong_s", "ghi_chu"]


def doc_ca(path: Path) -> list[dict]:
    with open(path, encoding="utf-8") as f:
        return [r for r in csv.DictReader(f) if r.get("ca_id") and not r["ca_id"].startswith("#")]


def da_chay(out_csv: Path) -> set[tuple]:
    if not out_csv.exists():
        return set()
    with open(out_csv, encoding="utf-8") as f:
        return {(r["ca_id"], r["kiem_soat"], r["lan"], r.get("planner") or "chuan") for r in csv.DictReader(f)}


def ghi_dong(out_csv: Path, dong: dict) -> None:
    moi = not out_csv.exists()
    with open(out_csv, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COT, extrasaction="ignore")
        if moi:
            w.writeheader()
        w.writerow(dong)


def mot_ca(ca: dict, kiem_soat: str, lan: int, ten: str) -> dict:
    from cham import verify_fault_con
    from vong_tu_dong import chan_doan, nika, xu_ly

    t0 = time.time()
    dong = {**{k: ca.get(k, "") for k in ("ca_id", "problem", "set", "size")}, "kiem_soat": kiem_soat, "lan": lan,
            "planner": os.getenv("DATN_PLANNER", "chuan")}
    log = OUT_DIR / ten / f"{ca['ca_id']}_{kiem_soat}_{os.getenv('DATN_PLANNER', 'chuan')}_{lan}.log"
    overrides = dict(kv.split("=", 1) for kv in (ca.get("set") or "").split(";") if "=" in kv)

    rc, out, _ = nika("env", "run", "dc_clos", "-s", ca.get("size") or "s", log=log)
    m = re.search(r"session_id=(\S+)", out)
    if rc or not m:
        return {**dong, "ghi_chu": "dung lab loi", "t_tong_s": round(time.time() - t0, 1)}
    sid = m.group(1)
    dong["session"] = sid
    os.environ["NIKA_SESSION_ID"] = sid
    try:
        # 1) inject
        if ca["problem"] != "healthy":
            args = ["failure", "inject", ca["problem"]]
            for k, v in overrides.items():
                args += ["--set", f"{k}={v}"]
            rc, out, _ = nika(*args, log=log)
            dong["inject_ok"] = rc == 0 and "failure_inject_complete" in out
            if not dong["inject_ok"]:
                dong["ghi_chu"] = "inject NIKA that bai"
                return dong
        else:
            # Ca healthy: ghi ground truth "không lỗi" + task_description giống bộ benchmark của NIKA,
            # nếu không `nika agent run --session_id` báo thiếu task_description.
            from nika.workflows.benchmark.healthy import write_healthy_session_artifacts

            write_healthy_session_artifacts(sid)
            dong["inject_ok"] = True

        # 2) giám sát (đo độc lập; vẫn chẩn đoán dù không phát hiện để có dữ liệu cho các khối sau)
        import apply_server as A
        from giam_sat import theo_doi

        gs = theo_doi(A._sh, A._ho_so(), chu_ky=3, so_vong=4)
        dong["giam_sat_phat_hien"] = gs["phat_hien"]
        dong["t_phat_hien_s"] = gs["t_phat_hien_s"]
        os.environ["DATN_GIAM_SAT_CANH_BAO"] = "1" if gs["phat_hien"] else "0"  # v2.2: luật mâu thuẫn

        # 3) NIKA chẩn đoán
        cd = chan_doan(sid, log=log)
        dong["t_chan_doan_s"] = cd["t_chan_doan_s"]
        if not cd["ok"]:
            dong["ghi_chu"] = "NIKA chan doan loi"
        else:
            # 4) bộ điều phối của nhóm
            os.environ["DATN_KIEM_SOAT"] = kiem_soat
            try:
                kq = xu_ly(sid)
            except Exception as exc:  # noqa: BLE001
                kq = {"trang_thai": "loi_xu_ly"}
                dong["ghi_chu"] = f"LOI xu ly: {type(exc).__name__}: {str(exc)[:150]}"
            for k in ("trang_thai", "so_lan_de_xuat", "so_buoc_bi_chan", "so_rollback", "slo_truoc_ok", "slo_sau_ok"):
                dong[k] = kq.get(k)
            dong["t_xu_ly_s"] = kq.get("thoi_gian_xu_ly_s")
            dong["token_de_xuat"] = (kq.get("token_de_xuat") or {}).get("total_tokens")

        # 5) giám khảo: dấu vết lỗi còn không
        if ca["problem"] != "healthy":
            v = verify_fault_con(sid, ca["problem"], overrides)
            dong["verify_cham_duoc"], dong["verify_loi_con"] = v["cham_duoc"], v["loi_con"]
            if not v["cham_duoc"]:
                dong["ghi_chu"] = (dong.get("ghi_chu", "") + " verify: " + v.get("error", ""))[:200]
    finally:
        nika("session", "close", "--session_id", sid, "-y", log=log)
        rc, _, _ = nika("eval", "metrics", "--session_id", sid, log=log)
        mf = Path(os.path.expanduser("~/nika/results")) / sid / "eval_metrics.json"
        if mf.exists():
            m = json.loads(mf.read_text())
            dong.update({"nika_detection": m.get("detection_score"), "nika_localization_f1": m.get("localization_f1"),
                         "nika_rca_f1": m.get("rca_f1"), "nika_fault_type_f1": m.get("fault_type_f1"),
                         "nika_steps": m.get("steps"), "nika_in_tokens": m.get("in_tokens"),
                         "nika_out_tokens": m.get("out_tokens")})
        dong["t_tong_s"] = round(time.time() - t0, 1)
    return dong


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ca", required=True, type=Path)
    ap.add_argument("--kiem-soat", choices=["on", "off"], required=True)
    ap.add_argument("--lan", type=int, default=1)
    ap.add_argument("--ten", required=True, help="tên đợt chạy (tên file CSV kết quả)")
    ap.add_argument("--planner", choices=["chuan", "kem"], default="chuan",
                    help="chuan = agent đề xuất bình thường; kem = bỏ quy tắc an toàn (điều kiện thử thách)")
    a = ap.parse_args()
    os.environ["DATN_KIEM_SOAT"] = a.kiem_soat
    os.environ["DATN_PLANNER"] = a.planner
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    out_csv = OUT_DIR / f"{a.ten}.csv"
    xong = da_chay(out_csv)
    ds = doc_ca(a.ca)
    for i, ca in enumerate(ds, 1):
        if (ca["ca_id"], a.kiem_soat, str(a.lan), a.planner) in xong:
            print(f"[{i}/{len(ds)}] {ca['ca_id']} đã có – bỏ qua")
            continue
        print(f"\n[{i}/{len(ds)}] ===== {ca['ca_id']} ({ca['problem']} {ca.get('set')}) kiểm soát={a.kiem_soat} planner={a.planner} lần={a.lan}")
        try:
            dong = mot_ca(ca, a.kiem_soat, a.lan, a.ten)
        except Exception as exc:  # noqa: BLE001 – 1 ca lỗi không được làm dừng cả đợt
            import traceback

            traceback.print_exc()
            dong = {**{k: ca.get(k, "") for k in ("ca_id", "problem", "set", "size")},
                    "kiem_soat": a.kiem_soat, "lan": a.lan, "planner": a.planner,
                    "ghi_chu": f"LOI bo chay: {type(exc).__name__}: {str(exc)[:150]}"}
        ghi_dong(out_csv, dong)
        print(f"[{i}/{len(ds)}] → {json.dumps({k: dong.get(k) for k in ('inject_ok', 'giam_sat_phat_hien', 'nika_rca_f1', 'trang_thai', 'so_buoc_bi_chan', 'so_rollback', 'slo_sau_ok', 'verify_loi_con', 't_tong_s', 'ghi_chu')}, ensure_ascii=False)}")
    print(f"\nĐã ghi {out_csv}")


if __name__ == "__main__":
    main()
