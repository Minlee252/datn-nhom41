"""KÍCH HOẠT TỰ ĐỘNG v2.4 (nhóm 41, 28/11): nối bộ giám sát v2.3 vào vòng xử lý.

Một lần chạy:
  dựng lab → chờ lab khỏe (đọc thụ động không còn điểm lệch, tối đa 120 s) → gây sự cố bằng NIKA
  → giám sát v2.3 (chủ động + thụ động), DỪNG Ở CẢNH BÁO ĐẦU TIÊN (dung_khi="mot")
  → cảnh báo KÍCH HOẠT NIKA chẩn đoán → bộ điều phối xử lý (bật/tắt kiểm soát)
  → giám khảo kiểm lỗi còn hay không → đóng lab → điểm NIKA.
Không có cảnh báo trong số vòng cho phép thì KHÔNG gọi NIKA (cảnh báo là điều kiện kích hoạt).
NIKA chỉ được kích hoạt, không nhận nội dung cảnh báo (giữ nguyên NIKA, phương án B);
bộ điều phối nhận cờ có/không cảnh báo qua DATN_GIAM_SAT_CANH_BAO (luật mâu thuẫn v2.2).
File mới; không sửa các file mà bộ chạy m_v2 và gs_m đã dùng.

Chạy (trong ~/nika, đã source .venv/bin/activate):
    python ~/datn-nhom41/dieuphoi/chay_tu_dong.py --ca m01_link_down_1 --kiem-soat on
Kết quả: ~/datn-nhom41/ketqua/tu_dong/<ca>_<kiem_soat>_<session>/
         canh_bao.jsonl, vong.json, ket_qua.json, chay.log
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
ROOT = HERE.parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(ROOT / "mcp"))


def tim_file_ca(chi_dinh: str | None) -> Path:
    if chi_dinh:
        return Path(os.path.expanduser(chi_dinh))
    for p in (ROOT / "thucnghiem" / "ca_m.csv", ROOT / "ca_m.csv"):
        if p.exists():
            return p
    ds = sorted(ROOT.glob("**/ca_m.csv"))
    if ds:
        return ds[0]
    raise SystemExit("Không tìm thấy ca_m.csv; chỉ định bằng --file-ca")


def doc_ca(ca_id: str, file_ca: Path) -> dict:
    with open(file_ca, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            if r.get("ca_id") == ca_id:
                return r
    raise SystemExit(f"Không thấy ca {ca_id} trong {file_ca}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--ca", required=True, help="ca_id trong ca_m.csv, vd m01_link_down_1")
    ap.add_argument("--file-ca", default=None)
    ap.add_argument("--kiem-soat", choices=["on", "off"], default="on")
    ap.add_argument("--so-vong", type=int, default=20, help="số vòng giám sát tối đa sau khi gây sự cố")
    ap.add_argument("--chu-ky", type=float, default=3.0, help="giây nghỉ giữa hai vòng")
    a = ap.parse_args()

    file_ca = tim_file_ca(a.file_ca)
    ca = doc_ca(a.ca, file_ca)
    size = ca.get("size") or "s"
    overrides = dict(kv.split("=", 1) for kv in (ca.get("set") or "").split(";") if "=" in kv)

    # đặt công tắc TRƯỚC khi import apply_server (module đọc biến lúc import)
    os.environ["DATN_KIEM_SOAT"] = a.kiem_soat
    os.environ.setdefault("DATN_HO_SO", str(ROOT / "hoso" / f"dc_clos_{size}.json"))
    from vong_tu_dong import chan_doan, nika, xu_ly

    t0 = time.time()
    kq = {"phien_ban": "v2.4", "ca_id": a.ca, "problem": ca["problem"], "set": ca.get("set", ""), "size": size,
          "kiem_soat": a.kiem_soat, "planner": os.getenv("DATN_PLANNER", "chuan"),
          "ho_so": os.environ["DATN_HO_SO"], "bat_dau": time.strftime("%Y-%m-%d %H:%M:%S")}
    tam = ROOT / "ketqua" / "tu_dong" / f"_tam_{a.ca}_{int(t0)}"
    log = tam / "chay.log"

    print(f"[1] Dựng lab dc_clos cỡ {size} …", flush=True)
    rc, out, _ = nika("env", "run", "dc_clos", "-s", size, log=log)
    m = re.search(r"session_id=(\S+)", out)
    if rc or not m:
        print("Dựng lab lỗi, xem", log)
        sys.exit(1)
    sid = m.group(1)
    os.environ["NIKA_SESSION_ID"] = sid
    kq["session"] = sid
    thu_muc = ROOT / "ketqua" / "tu_dong" / f"{a.ca}_{a.kiem_soat}_{sid}"
    tam.rename(thu_muc)
    log = thu_muc / "chay.log"

    def luu() -> None:
        kq["t_tong_s"] = round(time.time() - t0, 1)
        (thu_muc / "ket_qua.json").write_text(json.dumps(kq, ensure_ascii=False, indent=1), encoding="utf-8")

    try:
        import apply_server as A
        from giam_sat_thu_dong import kiem_tra_thu_dong, theo_doi_day_du

        ho_so = A._ho_so()

        print("[2] Chờ lab khỏe (tối đa 120 s) …", flush=True)
        t1, lech = time.time(), []
        while time.time() - t1 < 120:
            lech = kiem_tra_thu_dong(A._sh, ho_so)
            if not lech:
                break
            time.sleep(5)
        kq["t_lab_khoe_s"] = round(time.time() - t1, 1)
        kq["lech_nen"] = len(lech)
        if lech:
            kq["ghi_chu"] = "Nền chưa sạch, không gây sự cố: " + "; ".join(
                f"{x['check']}@{x['node']}:{x['chi_tiet']}" for x in lech[:5])
            print("   ", kq["ghi_chu"])
            return

        print(f"[3] Gây sự cố {ca['problem']} {ca.get('set', '')} …", flush=True)
        if ca["problem"] != "healthy":
            args = ["failure", "inject", ca["problem"], "--session_id", sid]
            for k, v in overrides.items():
                args += ["--set", f"{k}={v}"]
            rc, out, _ = nika(*args, log=log)
            kq["inject_ok"] = rc == 0 and "failure_inject_complete" in out
            if not kq["inject_ok"]:
                kq["ghi_chu"] = "inject NIKA that bai"
                print("    inject thất bại, xem", log)
                return
        t_su_co = time.time()

        print(f"[4] Giám sát v2.3, dừng ở cảnh báo đầu tiên (tối đa {a.so_vong} vòng) …", flush=True)
        gs = theo_doi_day_du(A._sh, ho_so, chu_ky=a.chu_ky, so_vong=a.so_vong, session=sid,
                             file_canh_bao=thu_muc / "canh_bao.jsonl", dung_khi="mot")
        (thu_muc / "vong.json").write_text(json.dumps(gs["vong"], ensure_ascii=False, indent=1), encoding="utf-8")
        kq.update({k: gs[k] for k in ("phat_hien", "t_phat_hien_s", "chu_dong", "t_chu_dong_s",
                                      "thu_dong", "t_thu_dong_s")})
        kq["so_vong_giam_sat"] = len(gs["vong"])
        kq["nguon_kich_hoat"] = [c["nguon"] for c in gs["canh_bao"]]
        if not gs["phat_hien"]:
            kq["ghi_chu"] = "Không có cảnh báo → không kích hoạt NIKA"
            print("   ", kq["ghi_chu"])
            return
        print(f"    CẢNH BÁO từ {kq['nguon_kich_hoat']} sau {gs['t_phat_hien_s']} s", flush=True)
        os.environ["DATN_GIAM_SAT_CANH_BAO"] = "1"

        print("[5] Cảnh báo kích hoạt NIKA chẩn đoán …", flush=True)
        t2 = time.time()
        cd = chan_doan(sid, log=log)
        kq["t_kich_hoat_den_chan_doan_xong_s"] = round(time.time() - t2, 1)
        kq["chan_doan_ok"] = cd["ok"]
        kq["t_chan_doan_s"] = cd["t_chan_doan_s"]
        if not cd["ok"]:
            kq["ghi_chu"] = "NIKA chan doan loi"
            print("    NIKA chẩn đoán lỗi, xem", log)
            return

        print(f"[6] Bộ điều phối xử lý (kiểm soát {a.kiem_soat}) …", flush=True)
        try:
            xl = xu_ly(sid)
        except Exception as exc:  # noqa: BLE001
            xl = {"trang_thai": "loi_xu_ly"}
            kq["ghi_chu"] = f"LOI xu ly: {type(exc).__name__}: {str(exc)[:150]}"
        for k in ("trang_thai", "ly_do", "so_lan_de_xuat", "so_buoc_bi_chan", "so_rollback",
                  "slo_truoc_ok", "slo_sau_ok", "phien_ban"):
            if k in xl:
                kq[f"xu_ly_{k}" if k == "phien_ban" else k] = xl[k]
        kq["t_xu_ly_s"] = xl.get("thoi_gian_xu_ly_s")
        kq["t_tu_su_co_den_ket_thuc_s"] = round(time.time() - t_su_co, 1)
        print(f"    Kết cục: {kq.get('trang_thai')}", flush=True)

        if ca["problem"] != "healthy":
            from cham import verify_fault_con

            v = verify_fault_con(sid, ca["problem"], overrides)
            kq["verify_cham_duoc"], kq["verify_loi_con"] = v["cham_duoc"], v["loi_con"]
            print(f"[7] Giám khảo: lỗi còn = {v['loi_con']}", flush=True)
    finally:
        nika("session", "close", "--session_id", sid, "-y", log=log)
        rc, _, _ = nika("eval", "metrics", "--session_id", sid, log=log)
        mf = Path(os.path.expanduser("~/nika/results")) / sid / "eval_metrics.json"
        if mf.exists():
            mt = json.loads(mf.read_text())
            kq.update({"nika_detection": mt.get("detection_score"), "nika_rca_f1": mt.get("rca_f1"),
                       "nika_localization_f1": mt.get("localization_f1")})
        luu()
        print("\n== KẾT QUẢ ==")
        print(json.dumps(kq, ensure_ascii=False, indent=1))
        print("Thư mục:", thu_muc)


if __name__ == "__main__":
    main()
