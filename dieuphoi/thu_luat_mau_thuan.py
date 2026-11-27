"""Kiểm thử nhánh luật mâu thuẫn (v2.2) KHÔNG cần lab, KHÔNG gọi LLM.

Giả lập phiếu nộp của NIKA = "không bất thường", chạy de_xuat.chay() với 4 tổ hợp
(kiểm soát on/off × giám sát cảnh báo có/không). Kết quả ghi vào /tmp, không đụng ketqua/.
Chạy: cd ~/datn-nhom41 && python3 /mnt/d/Do_an_v2/thu_muc_lam_viec/thu_luat_mau_thuan.py
"""
import asyncio
import os
import sys
from pathlib import Path

os.environ["DATN_KETQUA_VONG"] = "/tmp/thu_luat_mau_thuan"
os.environ.setdefault("DATN_HO_SO", str(Path.home() / "datn-nhom41/hoso/dc_clos_m.json"))
sys.path.insert(0, str(Path.home() / "datn-nhom41/dieuphoi"))
import de_xuat  # noqa: E402

de_xuat.doc_phieu_nop = lambda sid: {"is_anomaly": False, "root_causes": []}

mong_doi = {("on", "1"): "chuyen_nguoi", ("on", "0"): "khong_can_xu_ly",
            ("off", "1"): "khong_can_xu_ly", ("off", "0"): "khong_can_xu_ly"}
dat = 0
for (ks, cb), md in mong_doi.items():
    os.environ["DATN_KIEM_SOAT"], os.environ["DATN_GIAM_SAT_CANH_BAO"] = ks, cb
    kq = asyncio.run(de_xuat.chay(f"thu_{ks}_{cb}"))
    ok = kq["trang_thai"] == md
    dat += ok
    print(f"kiểm soát={ks:3} cảnh báo={cb} → {kq['trang_thai']:16} ly_do={kq.get('ly_do')}  "
          f"mong đợi {md}: {'ĐẠT' if ok else 'SAI'}")
print(f"\n{dat}/4 ĐẠT")
