"""TỔNG HỢP ĐỢT "CHỈ GIÁM SÁT" (nhóm 41, v2.3) – câu hỏi 1.

Chạy:  python3 ~/datn-nhom41/dieuphoi/tong_hop_giam_sat.py ketqua/giamsat/gs_m.csv
In: (1) kiểm tra dữ liệu (trùng lần chạy, lệch nền, lỗi), (2) bảng theo loại sự cố: chủ động / thụ động /
chỉ một nguồn / không nguồn nào, thời gian phát hiện, (3) triệu chứng thụ động tiêu biểu của từng loại.
Mỗi dòng CSV là một lần chạy độc lập (session khác nhau), kể cả khi cùng (ca_id, lan).

v2.3.2 (27/11): XẾP LẠI NGUỒN theo bản chất phép đo, đọc từ canh_bao.jsonl:
  - chủ động = chỉ ping / DNS / HTTP (lưu lượng thử, góc nhìn người dùng);
  - thụ động = đọc trạng thái thiết bị, GỒM CẢ phép đếm phiên BGP (trước đây nằm chung bộ đo chủ động).
  Lý do: ca m01_link_down_2 (leaf–spine) không làm lỗi ping/DNS/HTTP nào; chỉ phép đếm BGP báo.
"""

from __future__ import annotations

import csv
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

NHOM = {"link_down": "Liên kết", "link_packet_corruption": "Liên kết", "frr_service_down": "BGP",
        "bgp_missing_route_advertisement": "BGP", "bgp_acl_block": "BGP", "http_acl_block": "Lọc/chuyển tiếp",
        "host_static_blackhole": "Lọc/chuyển tiếp", "dns_service_down": "Dịch vụ/host",
        "host_incorrect_gateway": "Dịch vụ/host", "bgp_hijacking": "Tấn công", "web_dos_attack": "Tấn công",
        "healthy": "Bình thường"}


CHU_DONG = {"ping", "dns", "http"}


def xep_lai(r: dict, thu_muc: Path) -> None:
    """Ghi đè chu_dong/thu_dong của dòng r theo bản chất phép đo (đọc canh_bao.jsonl)."""
    fcb = thu_muc / r["session"] / "canh_bao.jsonl"
    cd, td, t_cd, t_td = False, False, None, None
    if fcb.exists():
        for line in open(fcb, encoding="utf-8"):
            b = json.loads(line)
            loai = {x.get("check") for x in b["trieu_chung"]}
            if b["nguon"] == "chu_dong":
                if loai & CHU_DONG:
                    cd, t_cd = True, b["t_phat_hien_s"]
                if "bgp" in loai:
                    td, t_td = True, min(x for x in (t_td, b["t_phat_hien_s"]) if x is not None)
            else:
                td, t_td = True, min(x for x in (t_td, b["t_phat_hien_s"]) if x is not None)
    r["chu_dong"], r["thu_dong"] = str(cd), str(td)
    r["t_chu_dong_s"] = "" if t_cd is None else str(t_cd)
    r["t_thu_dong_s"] = "" if t_td is None else str(t_td)


def main() -> None:
    f = Path(sys.argv[1])
    rows = list(csv.DictReader(open(f, encoding="utf-8")))
    for r in rows:
        if r.get("session"):
            xep_lai(r, f.with_suffix(""))
    print(f"# Tổng hợp {f.name}: {len(rows)} dòng\n")

    # (1) kiểm tra dữ liệu
    dem = Counter((r["ca_id"], r["lan"]) for r in rows)
    print("## Kiểm tra dữ liệu")
    print(f"- số (ca_id, lần) khác nhau: {len(dem)}; số lần xuất hiện: {dict(Counter(dem.values()))}")
    print(f"- session khác nhau: {len({r['session'] for r in rows})}")
    print(f"- inject_ok khác True: {[r['ca_id'] for r in rows if r['inject_ok'] != 'True']}")
    print(f"- lệch nền > 0: {[(r['ca_id'], r['lech_nen']) for r in rows if r['lech_nen'] not in ('0', '')]}")
    print(f"- có ghi chú: {[(r['ca_id'], r['ghi_chu'][:60]) for r in rows if r['ghi_chu']]}")
    ok = [r for r in rows if r["inject_ok"] == "True"]

    # (2) bảng theo loại sự cố
    nhom = defaultdict(list)
    for r in ok:
        nhom[r["problem"]].append(r)
    print("\n## Phát hiện theo loại sự cố (mỗi ô: số lần / số lần chạy)\n")
    print("| Nhóm | Loại sự cố | n | Chủ động | Thụ động | Cả hai | Chỉ chủ động | Chỉ thụ động | Không | t chủ động TB (s) | t thụ động TB (s) |")
    print("|---|---|---|---|---|---|---|---|---|---|---|")
    tong = Counter()

    def tb(xs, k):
        v = [float(x[k]) for x in xs if x[k] not in ("", None)]
        return f"{sum(v) / len(v):.1f}" if v else "-"

    for p in sorted(nhom, key=lambda p: (list(NHOM).index(p) if p in NHOM else 99)):
        xs = nhom[p]
        cd = [x["chu_dong"] == "True" for x in xs]
        td = [x["thu_dong"] == "True" for x in xs]
        c = Counter()
        for a, b in zip(cd, td):
            c["cd"] += a
            c["td"] += b
            c["ca_hai"] += a and b
            c["chi_cd"] += a and not b
            c["chi_td"] += b and not a
            c["khong"] += not a and not b
        if p != "healthy":
            tong.update(c)
            tong["n"] += len(xs)
        n = len(xs)
        print(f"| {NHOM.get(p, '?')} | {p} | {n} | {c['cd']}/{n} | {c['td']}/{n} | {c['ca_hai']}/{n} | {c['chi_cd']}/{n} "
              f"| {c['chi_td']}/{n} | {c['khong']}/{n} | {tb(xs, 't_chu_dong_s')} | {tb(xs, 't_thu_dong_s')} |")
    n = tong["n"]
    tong["ket_hop"] = tong["cd"] + tong["chi_td"]
    print(f"| **Tổng ca có lỗi** | | {n} | {tong['cd']}/{n} | {tong['td']}/{n} | {tong['ca_hai']}/{n} | {tong['chi_cd']}/{n} "
          f"| {tong['chi_td']}/{n} | {tong['khong']}/{n} | | |")
    print(f"\nKết hợp hai nguồn phát hiện {tong['ket_hop']}/{n} lần có lỗi; báo nhầm ở ca healthy: "
          f"{sum(x['chu_dong'] == 'True' or x['thu_dong'] == 'True' for x in nhom.get('healthy', []))}/{len(nhom.get('healthy', []))}")

    # (3) triệu chứng thụ động tiêu biểu
    print("\n## Triệu chứng thụ động (loại kiểm tra bị lệch) theo loại sự cố")
    for p, xs in nhom.items():
        loai = Counter()
        for x in xs:
            for tc in filter(None, x["trieu_chung_thu_dong"].split("; ")):
                loai[tc.split("@")[0]] += 1
        print(f"- {p}: {dict(loai) or 'không'}; ví dụ: {xs[0]['trieu_chung_thu_dong'][:150] or '-'}")


if __name__ == "__main__":
    main()
