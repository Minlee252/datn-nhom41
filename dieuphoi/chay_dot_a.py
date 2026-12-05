"""BỘ CHẠY ĐỢT A (nhóm 41, 05/12/2026): chạy chay_tu_dong.py (v2.4) hàng loạt cho số liệu Chương 3.

KHÔNG phải thành phần của hệ thống và KHÔNG sửa file nào của hệ thống: chỉ gọi chay_tu_dong.py
như người chạy tay, mỗi lần chạy là một tiến trình con riêng (môi trường sạch, không mang trạng
thái của lần trước).

Lưới: 22 ca (thucnghiem/ca_m.csv) × planner {chuan, kem} × kiểm soát {on, off} × lần {1, 2} = 176.
Thứ tự: lần → ca → planner → kiểm soát.

Sổ chạy ketqua/dot_a/so_chay.csv: mỗi lần THỬ một dòng, cột 'ket':
  xong     – ô lưới đã có kết quả hợp lệ. Không phát hiện, NIKA lỗi, xử lý lỗi… đều là SỐ LIỆU, không chạy lại.
  chay_lai – lần thử không tính vì hệ thống chưa được chạy tới bước gây sự cố hoặc tiến trình chết:
             dựng lab lỗi, nền chưa sạch, NIKA inject thất bại, tiến trình con lỗi/quá giờ, thiếu ket_qua.json.
  bo_o     – ô đã thử 3 lần đều 'chay_lai'; bỏ qua, ghi lại để báo trong quyển.
Tự tiếp tục: ô đã có 'xong' hoặc 'bo_o' thì bỏ qua → dừng giữa chừng rồi chạy lại đúng lệnh là làm tiếp.
Trước mỗi lần chạy kiểm số dư DeepSeek; dưới 1 USD thì DỪNG (nạp tiền rồi chạy lại đúng lệnh).
Không bao giờ in khóa API.

Chạy (trong ~/nika, đã source .venv/bin/activate):
    python -u ~/datn-nhom41/dieuphoi/chay_dot_a.py
Chạy thử (sổ riêng so_chay_thu.csv, không tính vào đợt A):
    python -u ~/datn-nhom41/dieuphoi/chay_dot_a.py --thu m01_link_down_1:chuan:on m12_healthy:chuan:on
"""

from __future__ import annotations

import argparse
import csv
import fcntl
import json
import os
import re
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
FILE_CA = ROOT / "thucnghiem" / "ca_m.csv"
HO_SO = ROOT / "hoso" / "dc_clos_m.json"
OUT = ROOT / "ketqua" / "dot_a"
TU_DONG = ROOT / "ketqua" / "tu_dong"
NIKA_DIR = Path(os.path.expanduser("~/nika"))

PLANNERS = ("chuan", "kem")
KIEM_SOAT = ("on", "off")
SO_LAN = 2
SO_THU_TOI_DA = 3
QUA_GIO_S = 5400          # một lần chạy (NIKA tối đa 1800 s + xử lý + giám sát) – dư nhiều
SO_DU_TOI_THIEU = 1.0     # USD

COT = ["stt", "ca_id", "planner", "kiem_soat", "lan", "lan_thu", "bat_dau", "ket_thuc", "t_s",
       "so_du_truoc", "so_du_sau", "rc", "session", "thu_muc", "ket", "ly_do"]


def doc_ca() -> list[str]:
    with open(FILE_CA, encoding="utf-8") as f:
        return [r["ca_id"] for r in csv.DictReader(f)]


def luoi(ds_ca: list[str]) -> list[tuple[int, str, str, str, int]]:
    o, stt = [], 0
    for lan in range(1, SO_LAN + 1):
        for ca in ds_ca:
            for pl in PLANNERS:
                for ks in KIEM_SOAT:
                    stt += 1
                    o.append((stt, ca, pl, ks, lan))
    return o


def so_du() -> float | None:
    """Số dư USD của DeepSeek; None nếu không đọc được. Khóa chỉ đọc từ ~/nika/.env, không in."""
    try:
        khoa = ""
        for dong in (NIKA_DIR / ".env").read_text().splitlines():
            if dong.startswith("DEEPSEEK_API_KEY="):
                khoa = dong.split("=", 1)[1].strip().strip('"').strip("'")
        if not khoa:
            return None
        rq = urllib.request.Request("https://api.deepseek.com/user/balance",
                                    headers={"Authorization": f"Bearer {khoa}"})
        with urllib.request.urlopen(rq, timeout=20) as r:
            d = json.loads(r.read())
        for b in d.get("balance_infos", []):
            if b.get("currency") == "USD":
                return float(b["total_balance"])
    except Exception:  # noqa: BLE001
        return None
    return None


def doc_so(so: Path) -> list[dict]:
    if not so.exists():
        return []
    with open(so, encoding="utf-8") as f:
        return list(csv.DictReader(f))


def ghi_so(so: Path, dong: dict) -> None:
    moi = not so.exists()
    with open(so, "a", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COT)
        if moi:
            w.writeheader()
        w.writerow({k: dong.get(k, "") for k in COT})


def chay_mot(stt: int, ca: str, pl: str, ks: str, lan: int, lan_thu: int, thu_log: Path) -> dict:
    env = {k: v for k, v in os.environ.items() if not k.startswith("DATN_") and k != "NIKA_SESSION_ID"}
    env.update({"DATN_PLANNER": pl, "DATN_HO_SO": str(HO_SO), "PYTHONUNBUFFERED": "1"})
    log = thu_log / f"{stt:03d}_{ca}_{pl}_{ks}_l{lan}_t{lan_thu}.log"
    lenh = [sys.executable, "-u", str(HERE / "chay_tu_dong.py"), "--ca", ca, "--file-ca", str(FILE_CA),
            "--kiem-soat", ks]
    t0 = time.time()
    with open(log, "w", encoding="utf-8") as f:
        p = subprocess.Popen(lenh, cwd=NIKA_DIR, env=env, stdout=f, stderr=subprocess.STDOUT,
                             start_new_session=True)
        try:
            rc = p.wait(timeout=QUA_GIO_S)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGTERM)
            time.sleep(10)
            if p.poll() is None:
                os.killpg(p.pid, signal.SIGKILL)
            rc = -9
    out = log.read_text(encoding="utf-8", errors="replace")
    m = re.search(r"^Thư mục: (.+)$", out, re.M)
    thu_muc = Path(m.group(1).strip()) if m else None
    if thu_muc is None:  # tiến trình chết trước khi in: tìm thư mục mới nhất của ô này
        ung = [d for d in TU_DONG.glob(f"{ca}_{ks}_*") if d.stat().st_mtime >= t0 - 5]
        thu_muc = max(ung, key=lambda d: d.stat().st_mtime) if ung else None
    sid = thu_muc.name[len(f"{ca}_{ks}_"):] if thu_muc else ""
    if rc == -9 and sid:  # quá giờ: đóng lab để lần sau dựng sạch
        subprocess.run(["nika", "session", "close", "--session_id", sid, "-y"], cwd=NIKA_DIR,
                       capture_output=True, timeout=600)

    kq = {}
    if thu_muc and (thu_muc / "ket_qua.json").exists():
        kq = json.loads((thu_muc / "ket_qua.json").read_text(encoding="utf-8"))
    if rc == -9:
        ket, ly_do = "chay_lai", "qua_gio"
    elif not kq:
        ket, ly_do = "chay_lai", f"khong_co_ket_qua(rc={rc})"
    elif kq.get("planner") != pl or kq.get("kiem_soat") != ks:
        ket, ly_do = "chay_lai", "sai_cau_hinh"
    elif (kq.get("lech_nen") or 0) > 0:
        ket, ly_do = "chay_lai", "nen_chua_sach"
    elif kq.get("inject_ok") is False:
        ket, ly_do = "chay_lai", "inject_that_bai"
    elif rc != 0 and kq.get("phat_hien"):
        # đã cảnh báo, tiến trình chết ở bước NIKA (vd lệnh nika quá 1800 s): là số liệu, không chạy lại
        ket, ly_do = "xong", f"tien_trinh_loi_sau_canh_bao(rc={rc})"
    elif rc != 0:
        ket, ly_do = "chay_lai", f"tien_trinh_loi(rc={rc})"
    else:
        ket, ly_do = "xong", kq.get("ghi_chu", "")
    return {"rc": rc, "session": sid, "thu_muc": str(thu_muc or ""), "ket": ket, "ly_do": ly_do,
            "t_s": round(time.time() - t0, 1), "trang_thai": kq.get("trang_thai", "")}


def thong_tin_phien_ban() -> dict:
    def git(thu_muc: Path, *a: str) -> str:
        p = subprocess.run(["git", "-C", str(thu_muc), *a], capture_output=True, text=True)
        return p.stdout.strip()
    return {"datn": git(ROOT, "describe", "--tags", "--always", "--dirty"),
            "datn_commit": git(ROOT, "rev-parse", "--short", "HEAD"),
            "nika_commit": git(NIKA_DIR, "rev-parse", "--short", "HEAD"),
            "ho_so": str(HO_SO), "file_ca": str(FILE_CA)}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--thu", nargs="+", default=None, metavar="CA:PLANNER:KIEM_SOAT",
                    help="chạy thử vài ô, ghi sổ riêng so_chay_thu.csv")
    a = ap.parse_args()

    OUT.mkdir(parents=True, exist_ok=True)
    khoa = open(OUT / ".chay_dot_a.lock", "w")
    try:
        fcntl.flock(khoa, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        raise SystemExit("Đang có một bộ chạy đợt A khác. Không chạy song song.")

    pb = thong_tin_phien_ban()
    if pb["datn"].endswith("-dirty"):
        raise SystemExit(f"Mã hệ thống có thay đổi chưa commit ({pb['datn']}). Dừng để giữ phiên bản cố định.")
    if not HO_SO.exists():
        raise SystemExit(f"Thiếu hồ sơ {HO_SO}")

    ds_ca = doc_ca()
    if a.thu:
        so = OUT / "so_chay_thu.csv"
        viec = []
        for i, x in enumerate(a.thu, 1):
            ca, pl, ks = x.split(":")
            if ca not in ds_ca or pl not in PLANNERS or ks not in KIEM_SOAT:
                raise SystemExit(f"Ô không hợp lệ: {x}")
            viec.append((900 + i, ca, pl, ks, 0))
    else:
        so = OUT / "so_chay.csv"
        viec = luoi(ds_ca)
        tt = OUT / "thong_tin.json"
        if not tt.exists():
            tt.write_text(json.dumps({**pb, "tao_luc": time.strftime("%Y-%m-%d %H:%M:%S"),
                                      "so_o": len(viec)}, ensure_ascii=False, indent=1), encoding="utf-8")
        elif json.loads(tt.read_text())["datn_commit"] != pb["datn_commit"]:
            raise SystemExit("Commit khác với lúc bắt đầu đợt A (xem thong_tin.json). Dừng.")
    thu_log = OUT / ("log_thu" if a.thu else "log")
    thu_log.mkdir(exist_ok=True)

    phien_nay: list[dict] = []
    print(f"Phiên bản: {pb['datn']} (commit {pb['datn_commit']}), NIKA {pb['nika_commit']}", flush=True)
    for stt, ca, pl, ks, lan in viec:
      while True:  # chạy lại ngay trong ô khi lần thử không tính, tối đa SO_THU_TOI_DA lần
        nguon = phien_nay if a.thu else doc_so(so)  # chạy thử: chỉ tính các dòng của lần gọi này
        so_dong = [r for r in nguon if (r["ca_id"], r["planner"], r["kiem_soat"], str(r["lan"])) == (ca, pl, ks, str(lan))]
        if any(r["ket"] in ("xong", "bo_o") for r in so_dong):
            break
        da_thu = len(so_dong)
        if da_thu >= SO_THU_TOI_DA:
            dong = {"stt": stt, "ca_id": ca, "planner": pl, "kiem_soat": ks, "lan": lan,
                    "lan_thu": da_thu, "ket": "bo_o", "ly_do": "da_thu_3_lan"}
            ghi_so(so, dong)
            phien_nay.append(dong)
            print(f"[{stt:03d}] {ca} {pl} {ks} lần {lan}: BỎ Ô (đã thử {da_thu} lần)", flush=True)
            break

        truoc = so_du()
        if truoc is None:
            print("    (không đọc được số dư, vẫn chạy)", flush=True)
        elif truoc < SO_DU_TOI_THIEU:
            raise SystemExit(f"Số dư {truoc:.2f} USD < {SO_DU_TOI_THIEU} USD. Nạp tiền rồi chạy lại đúng lệnh.")

        bat_dau = time.strftime("%Y-%m-%d %H:%M:%S")
        print(f"[{stt:03d}] {bat_dau} {ca} planner={pl} kiem_soat={ks} lần {lan} (thử {da_thu + 1}) …",
              flush=True)
        r = chay_mot(stt, ca, pl, ks, lan, da_thu + 1, thu_log)
        sau = so_du()
        dong = {"stt": stt, "ca_id": ca, "planner": pl, "kiem_soat": ks, "lan": lan,
                    "lan_thu": da_thu + 1, "bat_dau": bat_dau, "ket_thuc": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "t_s": r["t_s"], "so_du_truoc": "" if truoc is None else truoc,
                    "so_du_sau": "" if sau is None else sau, "rc": r["rc"], "session": r["session"],
                    "thu_muc": r["thu_muc"], "ket": r["ket"], "ly_do": r["ly_do"]}
        ghi_so(so, dong)
        phien_nay.append(dong)
        print(f"      → {r['ket']} {r['ly_do']} | trạng thái {r['trang_thai'] or '-'} | {r['t_s']} s | "
              f"số dư {truoc} → {sau}", flush=True)

    if not a.thu:
        con = [v for v in viec if not any(r["ket"] in ("xong", "bo_o") for r in doc_so(so)
                                          if (r["ca_id"], r["planner"], r["kiem_soat"], r["lan"]) ==
                                          (v[1], v[2], v[3], str(v[4])))]
        print(f"\nCòn {len(con)} ô chưa xong." if con else "\nĐỢT A ĐÃ XONG ĐỦ 176 Ô.", flush=True)


if __name__ == "__main__":
    main()
